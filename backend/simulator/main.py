"""Single-leader ball simulator holding a dedicated Postgres advisory lock."""

import asyncio
import contextlib
import logging
import random
import signal

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.seed import seed_admin, seed_demo_match
from app.db.session import dispose_engine, get_engine, get_session_factory
from app.services.simulation_service import step_ball

logger = logging.getLogger(__name__)

# Stable 64-bit integer advisory lock ID for the demo match simulator
ADVISORY_LOCK_ID = 7_418_529_630_123


async def _try_acquire_leader_lock(conn: AsyncConnection) -> bool:
    result = await conn.execute(
        text("SELECT pg_try_advisory_lock(:lock_id)"),
        {"lock_id": ADVISORY_LOCK_ID},
    )
    return bool(result.scalar_one())


async def run_simulator() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    # Ensure demo match exists before starting simulation loop
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await seed_admin(session)
        await seed_demo_match(session)

    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    rng = random.Random()
    engine = get_engine()

    logger.info(
        "Simulator starting for match=%s interval=%.2fs innings_pause=%.1fs",
        settings.demo_match_id,
        settings.simulator_interval_seconds,
        settings.simulator_innings_pause_seconds,
    )

    try:
        while not stop_event.is_set():
            try:
                # Dedicated connection held open for the lifetime of leadership
                async with engine.connect() as lock_conn:
                    acquired = await _try_acquire_leader_lock(lock_conn)
                    if not acquired:
                        logger.info("Another simulator holds the leader lock; standing by")
                        with contextlib.suppress(TimeoutError):
                            await asyncio.wait_for(stop_event.wait(), timeout=2.0)
                        continue

                    logger.info("Acquired simulator leader lock")
                    try:
                        while not stop_event.is_set():
                            async with factory() as session:
                                payload, innings_ended = await step_ball(
                                    session,
                                    settings.demo_match_id,
                                    rng=rng,
                                    redis_client=redis_client,
                                    respect_paused=True,
                                )
                            if payload is not None:
                                logger.info(
                                    "Simulated ball seq=%s cycle=%s inn=%s %s.%s score=%s/%s",
                                    payload["seq"],
                                    payload["cycle"],
                                    payload["innings"],
                                    payload["over"],
                                    payload["ball"],
                                    payload["score"]["runs"],
                                    payload["score"]["wickets"],
                                )
                            delay = (
                                settings.simulator_innings_pause_seconds
                                if innings_ended
                                else settings.simulator_interval_seconds
                            )
                            with contextlib.suppress(TimeoutError):
                                await asyncio.wait_for(stop_event.wait(), timeout=delay)
                    finally:
                        with contextlib.suppress(Exception):
                            await lock_conn.execute(
                                text("SELECT pg_advisory_unlock(:lock_id)"),
                                {"lock_id": ADVISORY_LOCK_ID},
                            )
            except Exception:
                logger.exception("Simulator loop error; retrying in 2s")
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop_event.wait(), timeout=2.0)
    finally:
        await redis_client.aclose()
        await dispose_engine()
        logger.info("Simulator stopped")


if __name__ == "__main__":
    asyncio.run(run_simulator())
