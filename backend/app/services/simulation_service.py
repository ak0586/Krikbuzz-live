import json
import logging
import random
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ball import Ball
from app.models.match import Match, MatchState, Player
from app.services.cricket_rules import (
    DeliveryOutcome,
    InningsState,
    apply_delivery,
    compute_run_rate,
    format_overs,
    sample_delivery,
)
from app.services.prediction_service import (
    get_leaderboard,
    get_open_prediction_target,
    score_over_predictions,
)

logger = logging.getLogger(__name__)


def build_ball_payload(
    *,
    match_id: str,
    seq: int,
    cycle: int,
    innings: int,
    over: int,
    ball: int,
    batter_name: str,
    bowler_name: str,
    runs_bat: int,
    extras: int,
    extra_type: str | None,
    is_legal: bool,
    wicket_type: str | None,
    score_runs: int,
    score_wickets: int,
    score_legal_balls: int,
    commentary: str | None,
    created_at: datetime,
) -> dict[str, Any]:
    ts = created_at.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {
        "type": "ball",
        "seq": seq,
        "matchId": match_id,
        "cycle": cycle,
        "innings": innings,
        "over": over,
        "ball": ball,
        "batter": batter_name,
        "bowler": bowler_name,
        "runs": runs_bat,
        "extras": extras,
        "extraType": extra_type,
        "isLegal": is_legal,
        "wicket": wicket_type,
        "score": {
            "runs": score_runs,
            "wickets": score_wickets,
            "overs": format_overs(score_legal_balls),
            "runRate": compute_run_rate(score_runs, score_legal_balls),
        },
        "commentary": commentary,
        "ts": ts,
    }


def _team_rosters(
    match: Match,
    players: list[Player],
    innings: int,
) -> tuple[list[int], list[int], list[int], list[int]]:
    team_a_bat = [p.id for p in players if p.team == match.team_a]
    team_b_bat = [p.id for p in players if p.team == match.team_b]
    team_a_bowl = [p.id for p in players if p.team == match.team_a and p.is_bowler] or team_a_bat
    team_b_bowl = [p.id for p in players if p.team == match.team_b and p.is_bowler] or team_b_bat

    if innings == 1:
        return team_a_bat, team_b_bat, team_b_bowl, team_a_bowl
    return team_b_bat, team_a_bat, team_a_bowl, team_b_bowl


async def step_ball(
    session: AsyncSession,
    match_id: str,
    *,
    outcome: DeliveryOutcome | None = None,
    rng: random.Random | None = None,
    redis_client: Redis | None = None,
    respect_paused: bool = False,
) -> tuple[dict[str, Any] | None, bool]:
    """Commit one delivery inside a Postgres transaction, then publish to Redis.

    Returns (ball_payload, innings_ended). When respect_paused=True and match is paused,
    returns (None, False) without modifying state.
    """
    state_res = await session.execute(
        select(MatchState).where(MatchState.match_id == match_id).with_for_update()
    )
    state = state_res.scalar_one_or_none()
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found",
        )

    if respect_paused and state.paused:
        await session.rollback()
        return None, False

    match_res = await session.execute(select(Match).where(Match.id == match_id))
    match = match_res.scalar_one_or_none()
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found",
        )

    players_res = await session.execute(
        select(Player)
        .where(Player.match_id == match_id)
        .order_by(Player.team, Player.batting_order)
    )
    players = list(players_res.scalars().all())
    player_names = {p.id: p.name for p in players}

    batting_order, next_batting_order, bowlers, next_bowlers = _team_rosters(
        match, players, state.innings
    )

    dismissed_res = await session.execute(
        select(Ball.out_player_id).where(
            Ball.match_id == match_id,
            Ball.cycle == state.cycle,
            Ball.innings == state.innings,
            Ball.out_player_id.is_not(None),
        )
    )
    dismissed_ids = {pid for pid in dismissed_res.scalars().all() if pid is not None}

    striker_id = state.striker_id if state.striker_id is not None else batting_order[0]
    non_striker_id = state.non_striker_id if state.non_striker_id is not None else batting_order[1]
    bowler_id = state.bowler_id if state.bowler_id is not None else bowlers[0]

    innings_state = InningsState(
        cycle=state.cycle,
        innings=state.innings,
        over=state.over,
        legal_balls=state.legal_balls,
        runs=state.runs,
        wickets=state.wickets,
        striker_id=striker_id,
        non_striker_id=non_striker_id,
        bowler_id=bowler_id,
        next_seq=state.next_seq,
        target=state.target,
    )

    chosen = outcome if outcome is not None else sample_delivery(rng or random.Random())
    transition = apply_delivery(
        innings_state,
        chosen,
        batting_order=batting_order,
        next_batting_order=next_batting_order,
        bowlers=bowlers,
        next_bowlers=next_bowlers,
        dismissed_ids=dismissed_ids,
    )

    now = datetime.now(UTC)
    b = transition.ball
    ball_row = Ball(
        match_id=match_id,
        seq=b.seq,
        cycle=b.cycle,
        innings=b.innings,
        over=b.over,
        ball=b.ball,
        batter_id=b.batter_id,
        bowler_id=b.bowler_id,
        runs_bat=b.runs_bat,
        extras=b.extras,
        extra_type=b.extra_type,
        is_legal=b.is_legal,
        wicket_type=b.wicket_type,
        out_player_id=b.out_player_id,
        score_runs=b.score_runs,
        score_wickets=b.score_wickets,
        score_legal_balls=b.score_legal_balls,
        commentary=None,
        commentary_source=None,
        created_at=now,
    )
    session.add(ball_row)

    ns = transition.next_state
    state.cycle = ns.cycle
    state.innings = ns.innings
    state.over = ns.over
    state.legal_balls = ns.legal_balls
    state.runs = ns.runs
    state.wickets = ns.wickets
    state.striker_id = ns.striker_id
    state.non_striker_id = ns.non_striker_id
    state.bowler_id = ns.bowler_id
    state.next_seq = ns.next_seq
    state.target = ns.target

    scored_count = 0
    if transition.over_ended or transition.innings_ended:
        # Flush the newly inserted ball so sum() inside score_over_predictions includes it
        await session.flush()
        scored_count = await score_over_predictions(
            session,
            match_id=match_id,
            cycle=b.cycle,
            innings=b.innings,
            over=b.over,
            innings_ended=transition.innings_ended,
        )

    open_target = await get_open_prediction_target(session, state)

    # Commit Postgres BEFORE publishing to Redis (critical invariant)
    await session.commit()

    payload = build_ball_payload(
        match_id=match_id,
        seq=b.seq,
        cycle=b.cycle,
        innings=b.innings,
        over=b.over,
        ball=b.ball,
        batter_name=player_names.get(b.batter_id, "Unknown"),
        bowler_name=player_names.get(b.bowler_id, "Unknown"),
        runs_bat=b.runs_bat,
        extras=b.extras,
        extra_type=b.extra_type,
        is_legal=b.is_legal,
        wicket_type=b.wicket_type,
        score_runs=b.score_runs,
        score_wickets=b.score_wickets,
        score_legal_balls=b.score_legal_balls,
        commentary=None,
        created_at=now,
    )

    if redis_client is not None:
        try:
            await redis_client.publish(f"match:{match_id}", json.dumps(payload))
            if transition.over_ended or transition.innings_ended or b.ball == 1:
                window_event = {
                    "type": "prediction_window",
                    "matchId": match_id,
                    "openPrediction": {
                        "cycle": open_target.cycle,
                        "innings": open_target.innings,
                        "over": open_target.over,
                    },
                }
                await redis_client.publish(f"match:{match_id}", json.dumps(window_event))
            if scored_count > 0:
                lb = await get_leaderboard(session, match_id)
                lb_event = {
                    "type": "leaderboard",
                    "matchId": match_id,
                    "leaderboard": [entry.model_dump(mode="json") for entry in lb.leaderboard],
                }
                await redis_client.publish(f"match:{match_id}", json.dumps(lb_event))
        except Exception:
            logger.exception("Failed to publish ball seq=%s to Redis", b.seq)

    return payload, transition.innings_ended
