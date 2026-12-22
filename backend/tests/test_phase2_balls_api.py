import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.config import get_settings
from app.db.seed import TEAM_A, TEAM_A_PLAYERS, TEAM_B, TEAM_B_PLAYERS, seed_admin
from app.db.session import dispose_engine, get_session_factory
from app.main import app
from app.models.match import Match, MatchState, Player
from app.realtime.redis_client import close_redis_client


@pytest.fixture
async def isolated_match() -> AsyncIterator[tuple[AsyncClient, str]]:
    match_id = f"test-p2-{uuid.uuid4().hex[:8]}"
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await seed_admin(session)
        session.add(
            Match(
                id=match_id,
                title="Phase 2 Test Match",
                team_a=TEAM_A,
                team_b=TEAM_B,
                status="live",
            )
        )
        await session.flush()
        team_a_ids: list[int] = []
        team_b_bowlers: list[int] = []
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
            team_a_ids.append(p.id)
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
                team_b_bowlers.append(p.id)

        session.add(
            MatchState(
                match_id=match_id,
                cycle=1,
                innings=1,
                over=1,
                legal_balls=0,
                runs=0,
                wickets=0,
                striker_id=team_a_ids[0],
                non_striker_id=team_a_ids[1],
                bowler_id=team_b_bowlers[0],
                next_seq=1,
                target=None,
                paused=True,
            )
        )

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac, match_id
    finally:
        async with factory() as session, session.begin():
            await session.execute(delete(Match).where(Match.id == match_id))
        await close_redis_client()
        await dispose_engine()


async def test_simulate_step_and_balls_since_contract(
    isolated_match: tuple[AsyncClient, str],
) -> None:
    client, match_id = isolated_match
    settings = get_settings()
    login = await client.post(
        "/api/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    # Step 3 balls on isolated match (never touches live demo match!)
    stepped_seqs: list[int] = []
    for _ in range(3):
        resp = await client.post(
            f"/api/matches/{match_id}/simulate",
            json={"action": "step"},
            headers=headers,
        )
        assert resp.status_code == 200
        ball = resp.json()["ball"]
        assert ball is not None
        assert ball["type"] == "ball"
        assert ball["matchId"] == match_id
        assert "score" in ball and {"runs", "wickets", "overs", "runRate"} <= ball["score"].keys()
        stepped_seqs.append(ball["seq"])

    assert stepped_seqs == [1, 2, 3]

    # Fetch all since 0
    all_resp = await client.get(f"/api/matches/{match_id}/balls?since=0")
    assert all_resp.status_code == 200
    all_balls = all_resp.json()["balls"]
    assert [b["seq"] for b in all_balls] == [1, 2, 3]

    # Fetch since 1 -> strictly 2, 3
    since_resp = await client.get(f"/api/matches/{match_id}/balls?since=1")
    assert since_resp.status_code == 200
    assert [b["seq"] for b in since_resp.json()["balls"]] == [2, 3]

    # Missing match -> 404
    missing = await client.get("/api/matches/no-such-match/balls")
    assert missing.status_code == 404
