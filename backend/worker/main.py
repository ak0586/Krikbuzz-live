"""Async AI worker: generates ball commentary and G2 innings summaries off the live path."""

import asyncio
import contextlib
import json
import logging
import signal
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import case, func, select, update

from app.ai.commentary import CircuitBreaker, generate_commentary
from app.ai.provider import LLMProvider, get_llm_provider
from app.ai.summary import generate_innings_summary_text
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import dispose_engine, get_session_factory
from app.models.ball import Ball
from app.models.innings_summary import InningsSummary
from app.models.match import Player
from app.services.cricket_rules import format_overs

logger = logging.getLogger(__name__)


async def _process_ball_commentary(
    ball: dict[str, Any],
    *,
    redis_client: Redis,
    provider: LLMProvider,
    breaker: CircuitBreaker,
    timeout_seconds: float,
    skip_dot_balls: bool,
) -> None:
    match_id = str(ball.get("matchId", ""))
    seq = ball.get("seq")
    if not match_id or not isinstance(seq, int):
        return

    line, source = await generate_commentary(
        ball,
        provider,
        breaker,
        timeout_seconds=timeout_seconds,
        skip_dot_balls=skip_dot_balls,
    )

    factory = get_session_factory()
    async with factory() as session, session.begin():
        res = await session.execute(
            update(Ball)
            .where(Ball.match_id == match_id, Ball.seq == seq, Ball.commentary.is_(None))
            .values(commentary=line, commentary_source=source)
        )
        updated = int(res.rowcount or 0)

    if updated > 0:
        event = {
            "type": "commentary",
            "matchId": match_id,
            "ballSeq": seq,
            "commentary": line,
            "source": source,
        }
        with contextlib.suppress(Exception):
            await redis_client.publish(f"match:{match_id}", json.dumps(event))


async def _sweep_missing_commentary(
    *,
    redis_client: Redis,
    provider: LLMProvider,
    breaker: CircuitBreaker,
    timeout_seconds: float,
    skip_dot_balls: bool,
) -> None:
    cutoff = datetime.now(UTC) - timedelta(seconds=60)
    factory = get_session_factory()
    async with factory() as session:
        rows = list(
            (
                await session.execute(
                    select(Ball)
                    .where(Ball.commentary.is_(None), Ball.created_at >= cutoff)
                    .order_by(Ball.seq.asc())
                    .limit(50)
                )
            )
            .scalars()
            .all()
        )
        if not rows:
            return
        player_ids = {pid for r in rows for pid in (r.batter_id, r.bowler_id)}
        name_rows = (
            await session.execute(select(Player.id, Player.name).where(Player.id.in_(player_ids)))
        ).all()
        names: dict[int, str] = {int(pid): str(pname) for pid, pname in name_rows}

    for r in rows:
        ball_dict = {
            "matchId": r.match_id,
            "seq": r.seq,
            "over": r.over,
            "ball": r.ball,
            "batter": names.get(r.batter_id, "Batter"),
            "bowler": names.get(r.bowler_id, "Bowler"),
            "runs": r.runs_bat,
            "extras": r.extras,
            "extraType": r.extra_type,
            "wicket": r.wicket_type,
            "score": {
                "runs": r.score_runs,
                "wickets": r.score_wickets,
                "overs": format_overs(r.score_legal_balls),
            },
        }
        await _process_ball_commentary(
            ball_dict,
            redis_client=redis_client,
            provider=provider,
            breaker=breaker,
            timeout_seconds=timeout_seconds,
            skip_dot_balls=skip_dot_balls,
        )


async def generate_and_store_summary(
    *,
    match_id: str,
    cycle: int,
    innings: int,
    redis_client: Redis,
    provider: LLMProvider,
    timeout_seconds: float,
) -> dict[str, Any] | None:
    """Compute 3 grounded highlights and persist G2 summary if not already stored."""
    factory = get_session_factory()
    async with factory() as session:
        existing = await session.get(InningsSummary, (match_id, cycle, innings))
        if existing is not None:
            return None

        totals = (
            await session.execute(
                select(
                    func.coalesce(func.max(Ball.score_runs), 0),
                    func.coalesce(func.max(Ball.score_wickets), 0),
                    func.coalesce(func.max(Ball.score_legal_balls), 0),
                ).where(Ball.match_id == match_id, Ball.cycle == cycle, Ball.innings == innings)
            )
        ).one()
        runs, wickets, legal_balls = int(totals[0]), int(totals[1]), int(totals[2])
        if legal_balls == 0 and runs == 0:
            return None
        overs = format_overs(legal_balls)

        highlights: list[dict[str, Any]] = []
        top_bat = (
            await session.execute(
                select(
                    Player.name,
                    func.coalesce(func.sum(Ball.runs_bat), 0),
                    func.sum(case((Ball.is_legal.is_(True), 1), else_=0)),
                )
                .join(Player, Player.id == Ball.batter_id)
                .where(Ball.match_id == match_id, Ball.cycle == cycle, Ball.innings == innings)
                .group_by(Player.id, Player.name)
                .order_by(func.sum(Ball.runs_bat).desc())
                .limit(1)
            )
        ).first()
        if top_bat:
            b_runs, b_balls = int(top_bat[1]), int(top_bat[2])
            highlights.append(
                {
                    "type": "best_batter",
                    "player": top_bat[0],
                    "runs": b_runs,
                    "balls": b_balls,
                    "text": f"Top batter: {top_bat[0]} ({b_runs} off {b_balls}).",
                }
            )

        top_bowl = (
            await session.execute(
                select(
                    Player.name,
                    func.count(Ball.seq),
                )
                .join(Player, Player.id == Ball.bowler_id)
                .where(
                    Ball.match_id == match_id,
                    Ball.cycle == cycle,
                    Ball.innings == innings,
                    Ball.wicket_type.is_not(None),
                    Ball.wicket_type != "run_out",
                )
                .group_by(Player.id, Player.name)
                .order_by(func.count(Ball.seq).desc())
                .limit(1)
            )
        ).first()
        if top_bowl:
            wkts = int(top_bowl[1])
            highlights.append(
                {
                    "type": "best_bowler",
                    "player": top_bowl[0],
                    "wickets": wkts,
                    "text": f"Top bowler: {top_bowl[0]} ({wkts} wicket(s)).",
                }
            )

        big_over = (
            await session.execute(
                select(
                    Ball.over,
                    func.coalesce(func.sum(Ball.runs_bat + Ball.extras), 0),
                )
                .where(Ball.match_id == match_id, Ball.cycle == cycle, Ball.innings == innings)
                .group_by(Ball.over)
                .order_by(func.sum(Ball.runs_bat + Ball.extras).desc())
                .limit(1)
            )
        ).first()
        if big_over:
            ov, ov_runs = int(big_over[0]), int(big_over[1])
            highlights.append(
                {
                    "type": "biggest_over",
                    "over": ov,
                    "runs": ov_runs,
                    "text": f"Biggest over: over {ov} ({ov_runs} runs).",
                }
            )

    summary_text = await generate_innings_summary_text(
        cycle=cycle,
        innings=innings,
        runs=runs,
        wickets=wickets,
        overs=overs,
        highlights=highlights,
        provider=provider,
        timeout_seconds=timeout_seconds,
    )

    async with factory() as session, session.begin():
        existing_again = await session.get(InningsSummary, (match_id, cycle, innings))
        if existing_again is not None:
            return None
        session.add(
            InningsSummary(
                match_id=match_id,
                cycle=cycle,
                innings=innings,
                text=summary_text,
                highlights=highlights,
            )
        )

    event = {
        "type": "summary",
        "matchId": match_id,
        "cycle": cycle,
        "innings": innings,
        "text": summary_text,
        "highlights": highlights,
    }
    with contextlib.suppress(Exception):
        await redis_client.publish(f"match:{match_id}", json.dumps(event))
    return event


async def run_worker() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    provider = get_llm_provider()
    breaker = CircuitBreaker(failure_threshold=3, reset_seconds=30.0)
    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    sem = asyncio.Semaphore(8)

    async def _bounded_commentary(ball_data: dict[str, Any]) -> None:
        async with sem:
            await _process_ball_commentary(
                ball_data,
                redis_client=redis_client,
                provider=provider,
                breaker=breaker,
                timeout_seconds=settings.llm_timeout_seconds,
                skip_dot_balls=settings.commentary_skip_dot_balls,
            )

    async def _bounded_summary(mid: str, cyc: int, inn: int) -> None:
        await generate_and_store_summary(
            match_id=mid,
            cycle=cyc,
            innings=inn,
            redis_client=redis_client,
            provider=provider,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    async def _sweep_loop() -> None:
        while not stop_event.is_set():
            with contextlib.suppress(Exception):
                await _sweep_missing_commentary(
                    redis_client=redis_client,
                    provider=provider,
                    breaker=breaker,
                    timeout_seconds=settings.llm_timeout_seconds,
                    skip_dot_balls=settings.commentary_skip_dot_balls,
                )
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop_event.wait(), timeout=10.0)

    logger.info("AI worker starting (provider=%s)", provider.name)
    sweep_task = asyncio.create_task(_sweep_loop(), name="ai-commentary-sweep")
    bg_tasks: set[asyncio.Task[None]] = set()
    last_ball_key: dict[str, tuple[int, int]] = {}

    try:
        while not stop_event.is_set():
            pubsub = redis_client.pubsub()
            try:
                await pubsub.psubscribe("match:*")
                while not stop_event.is_set():
                    msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                    if msg is None:
                        continue
                    raw = msg.get("data")
                    if not isinstance(raw, str):
                        continue
                    try:
                        parsed = json.loads(raw)
                    except ValueError:
                        continue
                    if parsed.get("type") != "ball":
                        continue

                    # Track innings change to trigger G2 summary
                    match_id = str(parsed.get("matchId", ""))
                    key = (int(parsed.get("cycle", 0)), int(parsed.get("innings", 0)))
                    prev = last_ball_key.get(match_id)
                    if prev is not None and prev != key:
                        st = asyncio.create_task(_bounded_summary(match_id, prev[0], prev[1]))
                        bg_tasks.add(st)
                        st.add_done_callback(bg_tasks.discard)
                    last_ball_key[match_id] = key

                    t = asyncio.create_task(_bounded_commentary(parsed))
                    bg_tasks.add(t)
                    t.add_done_callback(bg_tasks.discard)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("AI worker Redis loop error; retrying in 1s")
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop_event.wait(), timeout=1.0)
            finally:
                with contextlib.suppress(Exception):
                    await pubsub.aclose()
    finally:
        sweep_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweep_task
        for t in list(bg_tasks):
            t.cancel()
        await redis_client.aclose()
        await dispose_engine()
        logger.info("AI worker stopped")


if __name__ == "__main__":
    asyncio.run(run_worker())
