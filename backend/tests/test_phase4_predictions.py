import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.db.seed import TEAM_A, TEAM_A_PLAYERS, TEAM_B, TEAM_B_PLAYERS
from app.db.session import dispose_engine, get_session_factory
from app.main import app
from app.models.match import Match, MatchState, Player
from app.models.prediction import Prediction
from app.models.user import User
from app.services.cricket_rules import DeliveryOutcome
from app.services.prediction_rules import (
    PredictionTarget,
    bucket_for_runs,
    compute_open_prediction_target,
    score_prediction,
)
from app.services.prediction_service import score_over_predictions
from app.services.simulation_service import step_ball


def test_bucket_and_scoring_rules() -> None:
    assert bucket_for_runs(0) == "0-5"
    assert bucket_for_runs(5) == "0-5"
    assert bucket_for_runs(6) == "6-10"
    assert bucket_for_runs(10) == "6-10"
    assert bucket_for_runs(11) == "11+"
    assert bucket_for_runs(24) == "11+"

    assert score_prediction("0-5", 4) == 10
    assert score_prediction("6-10", 4) == 3
    assert score_prediction("11+", 4) == 0

    assert score_prediction("6-10", 8) == 10
    assert score_prediction("0-5", 8) == 3
    assert score_prediction("11+", 8) == 3

    assert score_prediction("11+", 15) == 10
    assert score_prediction("6-10", 15) == 3
    assert score_prediction("0-5", 15) == 0


def test_open_prediction_window_rollover() -> None:
    # Over 1 not yet started
    assert compute_open_prediction_target(
        cycle=1, innings=1, over=1, current_over_started=False
    ) == PredictionTarget(cycle=1, innings=1, over=1)

    # Over 1 started -> next open is over 2
    assert compute_open_prediction_target(
        cycle=1, innings=1, over=1, current_over_started=True
    ) == PredictionTarget(cycle=1, innings=1, over=2)

    # Over 20 started in innings 1 -> innings 2 over 1 same cycle
    assert compute_open_prediction_target(
        cycle=1, innings=1, over=20, current_over_started=True
    ) == PredictionTarget(cycle=1, innings=2, over=1)

    # Over 20 started in innings 2 -> cycle + 1, innings 1, over 1
    assert compute_open_prediction_target(
        cycle=1, innings=2, over=20, current_over_started=True
    ) == PredictionTarget(cycle=2, innings=1, over=1)


@pytest.fixture
async def pred_env() -> AsyncIterator[tuple[AsyncClient, str, str, str]]:
    match_id = f"test-p4-{uuid.uuid4().hex[:8]}"
    email1 = f"p4u1-{uuid.uuid4().hex[:8]}@example.com"
    email2 = f"p4u2-{uuid.uuid4().hex[:8]}@example.com"
    factory = get_session_factory()

    async with factory() as session, session.begin():
        session.add(
            Match(
                id=match_id,
                title="Phase 4 Test Match",
                team_a=TEAM_A,
                team_b=TEAM_B,
                status="live",
            )
        )
        await session.flush()
        a_ids: list[int] = []
        b_bowlers: list[int] = []
        for order, (name, is_bowler) in enumerate(TEAM_A_PLAYERS, start=1):
            p = Player(
                match_id=match_id,
                team=TEAM_A,
                name=name,
                batting_order=order,
                is_bowler=is_bowler,
            )
            session.add(p)
            await session.flush()
            a_ids.append(p.id)
        for order, (name, is_bowler) in enumerate(TEAM_B_PLAYERS, start=1):
            p = Player(
                match_id=match_id,
                team=TEAM_B,
                name=name,
                batting_order=order,
                is_bowler=is_bowler,
            )
            session.add(p)
            await session.flush()
            if is_bowler:
                b_bowlers.append(p.id)

        session.add(
            MatchState(
                match_id=match_id,
                cycle=1,
                innings=1,
                over=1,
                legal_balls=0,
                runs=0,
                wickets=0,
                striker_id=a_ids[0],
                non_striker_id=a_ids[1],
                bowler_id=b_bowlers[0],
                next_seq=1,
                target=None,
                paused=True,
            )
        )

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            u1 = await ac.post(
                "/api/auth/signup",
                json={"email": email1, "password": "strongpassword123", "name": "Fan One"},
            )
            u2 = await ac.post(
                "/api/auth/signup",
                json={"email": email2, "password": "strongpassword123", "name": "Fan Two"},
            )
            assert u1.status_code == 201 and u2.status_code == 201
            yield ac, match_id, u1.json()["token"], u2.json()["token"]
    finally:
        async with factory() as session, session.begin():
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.execute(delete(User).where(User.email.in_([email1, email2])))
        await dispose_engine()


async def test_concurrent_double_prediction_and_scoring_and_idempotency(
    pred_env: tuple[AsyncClient, str, str, str],
) -> None:
    client, match_id, token1, token2 = pred_env
    h1 = {"Authorization": f"Bearer {token1}"}
    h2 = {"Authorization": f"Bearer {token2}"}

    # Unauthenticated -> 401
    unauth = await client.post(
        f"/api/matches/{match_id}/predictions",
        json={"innings": 1, "over": 1, "bucket": "6-10"},
    )
    assert unauth.status_code == 401

    # Concurrent double prediction by Fan One -> exactly one 201, one 409
    r1, r2 = await asyncio.gather(
        client.post(
            f"/api/matches/{match_id}/predictions",
            json={"innings": 1, "over": 1, "bucket": "6-10"},
            headers=h1,
        ),
        client.post(
            f"/api/matches/{match_id}/predictions",
            json={"innings": 1, "over": 1, "bucket": "0-5"},
            headers=h1,
        ),
    )
    assert sorted([r1.status_code, r2.status_code]) == [201, 409]

    # Fan Two predicts "11+" for over 1
    f2_res = await client.post(
        f"/api/matches/{match_id}/predictions",
        json={"innings": 1, "over": 1, "bucket": "11+"},
        headers=h2,
    )
    assert f2_res.status_code == 201

    # First delivery is an illegal wide -> over 1 is NOW STARTED & LOCKED!
    factory = get_session_factory()
    async with factory() as session:
        await step_ball(
            session,
            match_id,
            outcome=DeliveryOutcome(extras=1, extra_type="wide"),
        )

    # Late prediction for over 1 -> 409!
    late = await client.post(
        f"/api/matches/{match_id}/predictions",
        json={"innings": 1, "over": 1, "bucket": "0-5"},
        headers=h1,
    )
    assert late.status_code == 409

    # Over 2 is now open -> Fan One can predict over 2
    over2 = await client.post(
        f"/api/matches/{match_id}/predictions",
        json={"innings": 1, "over": 2, "bucket": "0-5"},
        headers=h1,
    )
    assert over2.status_code == 201

    # Complete over 1: 6 legal deliveries (7 bat runs) + 1 wide earlier = 8 runs ("6-10")
    outcomes = [
        DeliveryOutcome(runs_bat=1),
        DeliveryOutcome(runs_bat=2),
        DeliveryOutcome(runs_bat=4),
        DeliveryOutcome(runs_bat=0),
        DeliveryOutcome(runs_bat=0),
        DeliveryOutcome(runs_bat=0),
    ]
    async with factory() as session:
        for out in outcomes:
            await step_ball(session, match_id, outcome=out)

    # Idempotency: re-running score_over_predictions updates 0 rows
    async with factory() as session, session.begin():
        updated_again = await score_over_predictions(
            session,
            match_id=match_id,
            cycle=1,
            innings=1,
            over=1,
            innings_ended=False,
        )
        assert updated_again == 0

    # Leaderboard: Fan One (10) ahead of Fan Two (3)
    lb = await client.get(f"/api/matches/{match_id}/leaderboard")
    assert lb.status_code == 200
    rows = lb.json()["leaderboard"]
    assert len(rows) == 2
    assert rows[0]["name"] == "Fan One" and rows[0]["points"] == 10 and rows[0]["rank"] == 1
    assert rows[1]["name"] == "Fan Two" and rows[1]["points"] == 3 and rows[1]["rank"] == 2

    # Check Fan One's over 2 prediction is still unscored (points is None)
    async with factory() as session:
        res = await session.execute(
            select(Prediction).where(
                Prediction.match_id == match_id,
                Prediction.over == 2,
            )
        )
        p2 = res.scalar_one()
        assert p2.points is None


async def test_innings_end_voids_unstarted_predicted_overs(
    pred_env: tuple[AsyncClient, str, str, str],
) -> None:
    _client, match_id, _t1, _t2 = pred_env
    factory = get_session_factory()

    # Insert an unscored prediction for over 5 and jump state to 9 wickets
    async with factory() as session, session.begin():
        u = (await session.execute(select(User).limit(1))).scalar_one()
        session.add(
            Prediction(
                match_id=match_id,
                user_id=u.id,
                cycle=1,
                innings=1,
                over=5,
                bucket="6-10",
                points=None,
            )
        )
        state = await session.get(MatchState, match_id)
        assert state is not None
        state.wickets = 9

    # 10th wicket ends innings 1 mid-over (over 1)
    async with factory() as session:
        _payload, innings_ended = await step_ball(
            session,
            match_id,
            outcome=DeliveryOutcome(wicket_type="bowled"),
        )
        assert innings_ended is True

    # Over 5 prediction never started -> must be voided to 0 points
    async with factory() as session:
        res = await session.execute(
            select(Prediction).where(
                Prediction.match_id == match_id,
                Prediction.innings == 1,
                Prediction.over == 5,
            )
        )
        voided = res.scalar_one()
        assert voided.points == 0
