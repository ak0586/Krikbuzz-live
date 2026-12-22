"""Fixed parameterised SQL queries for Ask the Match. The LLM never writes SQL or numbers."""

from typing import Any

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.ask import classify_question, match_player_name, route_question_keywords
from app.ai.provider import LLMProvider
from app.core.config import get_settings
from app.models.ball import Ball
from app.models.match import Match, MatchState, Player
from app.models.user import User
from app.schemas.ask import AskResponse
from app.services.cricket_rules import compute_run_rate, format_overs
from app.services.rate_limit import check_sliding_window

ASK_RATE_LIMIT = 10
ASK_RATE_WINDOW_SECONDS = 60

_REFUSAL_UNSUPPORTED = (
    "I can only answer questions about the current match stats "
    "(score, run rate, top scorer, top wicket-taker, batter/bowler stats, last over, "
    "boundaries, target, or extras)."
)


async def _answer_intent(
    session: AsyncSession,
    *,
    match_id: str,
    state: MatchState,
    players: list[Player],
    intent: str,
    params: dict[str, str],
) -> str:
    cycle = state.cycle
    innings = state.innings
    roster_names = [p.name for p in players]
    name_to_id = {p.name: p.id for p in players}

    if intent == "score":
        overs = format_overs(state.legal_balls)
        rr = compute_run_rate(state.runs, state.legal_balls)
        target_part = f" Target is {state.target}." if state.target is not None else ""
        return (
            f"Cycle {cycle}, innings {innings}: {state.runs}/{state.wickets} "
            f"in {overs} overs (run rate {rr:.2f}).{target_part}"
        )

    if intent == "run_rate":
        rr = compute_run_rate(state.runs, state.legal_balls)
        overs = format_overs(state.legal_balls)
        return f"Current run rate is {rr:.2f} ({state.runs} runs in {overs} overs)."

    if intent == "target":
        if state.target is None:
            return f"No target set yet; innings 1 is in progress at {state.runs}/{state.wickets}."
        needed = max(0, state.target - state.runs)
        balls_left = max(0, 120 - state.legal_balls)
        return f"Target is {state.target}. {needed} runs needed from {balls_left} legal balls."

    if intent == "top_scorer":
        row = (
            await session.execute(
                select(
                    Player.name,
                    func.coalesce(func.sum(Ball.runs_bat), 0).label("runs"),
                    func.sum(case((Ball.is_legal.is_(True), 1), else_=0)).label("balls"),
                )
                .join(Player, Player.id == Ball.batter_id)
                .where(Ball.match_id == match_id, Ball.cycle == cycle)
                .group_by(Player.id, Player.name)
                .order_by(func.sum(Ball.runs_bat).desc())
                .limit(1)
            )
        ).first()
        if row is None:
            return "No batting data recorded yet in the current cycle."
        return (
            f"Top scorer in cycle {cycle} is {row[0]} "
            f"with {int(row[1])} runs off {int(row[2])} balls."
        )

    if intent == "top_wicket_taker":
        # Run-outs count as team wickets, NOT bowler wickets
        row = (
            await session.execute(
                select(
                    Player.name,
                    func.count(Ball.seq).label("wkts"),
                )
                .join(Player, Player.id == Ball.bowler_id)
                .where(
                    Ball.match_id == match_id,
                    Ball.cycle == cycle,
                    Ball.wicket_type.is_not(None),
                    Ball.wicket_type != "run_out",
                )
                .group_by(Player.id, Player.name)
                .order_by(func.count(Ball.seq).desc())
                .limit(1)
            )
        ).first()
        if row is None:
            return "No bowler wickets taken yet in the current cycle."
        return f"Top wicket-taker in cycle {cycle} is {row[0]} with {int(row[1])} wicket(s)."

    if intent == "batter_stats":
        raw_player = params.get("player", "")
        matched = match_player_name(raw_player, roster_names)
        if matched is None:
            return "I could not find that player in the match roster."
        pid = name_to_id[matched]
        row = (
            await session.execute(
                select(
                    func.coalesce(func.sum(Ball.runs_bat), 0),
                    func.sum(case((Ball.is_legal.is_(True), 1), else_=0)),
                    func.sum(case((Ball.runs_bat == 4, 1), else_=0)),
                    func.sum(case((Ball.runs_bat == 6, 1), else_=0)),
                ).where(
                    Ball.match_id == match_id,
                    Ball.cycle == cycle,
                    Ball.batter_id == pid,
                )
            )
        ).first()
        if row is None or int(row[1] or 0) == 0:
            return f"{matched} has not batted yet in cycle {cycle}."
        return (
            f"{matched} has {int(row[0])} runs off {int(row[1])} balls "
            f"({int(row[2] or 0)} fours, {int(row[3] or 0)} sixes) in cycle {cycle}."
        )

    if intent == "bowler_stats":
        raw_player = params.get("player", "")
        matched = match_player_name(raw_player, roster_names)
        if matched is None:
            return "I could not find that player in the match roster."
        pid = name_to_id[matched]
        row = (
            await session.execute(
                select(
                    func.sum(case((Ball.is_legal.is_(True), 1), else_=0)),
                    func.coalesce(func.sum(Ball.runs_bat + Ball.extras), 0),
                    func.sum(
                        case(
                            ((Ball.wicket_type.is_not(None)) & (Ball.wicket_type != "run_out"), 1),
                            else_=0,
                        )
                    ),
                ).where(
                    Ball.match_id == match_id,
                    Ball.cycle == cycle,
                    Ball.bowler_id == pid,
                )
            )
        ).first()
        if row is None or int(row[0] or 0) == 0:
            return f"{matched} has not bowled yet in cycle {cycle}."
        overs = format_overs(int(row[0]))
        return (
            f"{matched} figures in cycle {cycle}: "
            f"{int(row[2] or 0)}/{int(row[1] or 0)} in {overs} overs."
        )

    if intent == "last_over":
        last_over_res = await session.execute(
            select(Ball.innings, Ball.over)
            .where(Ball.match_id == match_id, Ball.cycle == cycle)
            .order_by(Ball.seq.desc())
            .limit(1)
        )
        last_pair = last_over_res.first()
        if last_pair is None:
            return "No deliveries bowled yet in the current cycle."
        inn, ov = int(last_pair[0]), int(last_pair[1])
        agg = (
            await session.execute(
                select(
                    func.coalesce(func.sum(Ball.runs_bat + Ball.extras), 0),
                    func.sum(case((Ball.wicket_type.is_not(None), 1), else_=0)),
                ).where(
                    Ball.match_id == match_id,
                    Ball.cycle == cycle,
                    Ball.innings == inn,
                    Ball.over == ov,
                )
            )
        ).one()
        return (
            f"Latest over (innings {inn}, over {ov}): "
            f"{int(agg[0])} runs, {int(agg[1] or 0)} wicket(s)."
        )

    if intent == "boundaries":
        agg = (
            await session.execute(
                select(
                    func.sum(case((Ball.runs_bat == 4, 1), else_=0)),
                    func.sum(case((Ball.runs_bat == 6, 1), else_=0)),
                ).where(Ball.match_id == match_id, Ball.cycle == cycle)
            )
        ).one()
        fours = int(agg[0] or 0)
        sixes = int(agg[1] or 0)
        return f"Cycle {cycle} boundaries: {fours} fours and {sixes} sixes ({fours + sixes} total)."

    if intent == "extras":
        agg = (
            await session.execute(
                select(
                    func.coalesce(func.sum(Ball.extras), 0),
                    func.sum(case((Ball.extra_type == "wide", 1), else_=0)),
                    func.sum(case((Ball.extra_type == "noball", 1), else_=0)),
                ).where(Ball.match_id == match_id, Ball.cycle == cycle)
            )
        ).one()
        return (
            f"Cycle {cycle} extras: {int(agg[0])} total "
            f"({int(agg[1] or 0)} wide(s), {int(agg[2] or 0)} no-ball(s))."
        )

    return _REFUSAL_UNSUPPORTED


async def ask_the_match(
    session: AsyncSession,
    *,
    match_id: str,
    user: User,
    question: str,
    redis_client: Redis,
    llm_provider: LLMProvider,
) -> AskResponse:
    exists = await session.execute(select(Match.id).where(Match.id == match_id))
    if exists.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    rate_key = f"rl:ask:{match_id}:{user.id}"
    allowed = await check_sliding_window(
        redis_client,
        rate_key,
        limit=ASK_RATE_LIMIT,
        window_seconds=ASK_RATE_WINDOW_SECONDS,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded: max 10 questions per minute",
        )

    state = await session.get(MatchState, match_id)
    if state is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match state not found")

    players = list(
        (await session.execute(select(Player).where(Player.match_id == match_id))).scalars().all()
    )
    roster = [p.name for p in players]

    settings = get_settings()
    intent_obj = await classify_question(
        question,
        roster,
        llm_provider,
        timeout_seconds=settings.llm_timeout_seconds,
    )
    if intent_obj.intent == "unsupported" and llm_provider.name == "fake":
        intent_obj = route_question_keywords(question, roster)

    params: dict[str, Any] = dict(intent_obj.params)
    answer = await _answer_intent(
        session,
        match_id=match_id,
        state=state,
        players=players,
        intent=intent_obj.intent,
        params={k: str(v) for k, v in params.items()},
    )
    return AskResponse(answer=answer, intent=intent_obj.intent)
