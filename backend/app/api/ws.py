import asyncio
import contextlib
import json
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.db.session import get_session_factory
from app.models.match import Match
from app.realtime.hub import ClientConnection, get_hub
from app.services.ball_service import list_balls_since

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ws"])

REPLAY_CHUNK_SIZE = 500
PING_INTERVAL_SECONDS = 20.0


def _ping_message() -> str:
    ts = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return json.dumps({"type": "ping", "ts": ts})


async def _replay_from_db(conn: ClientConnection, since: int) -> None:
    """Send all balls with seq > since in ascending order in bounded chunks."""
    factory = get_session_factory()
    cursor = since
    while not conn.closed:
        async with factory() as session:
            resp = await list_balls_since(
                session,
                conn.match_id,
                since=cursor,
                limit=REPLAY_CHUNK_SIZE,
            )
        if not resp.balls:
            break
        for ball in resp.balls:
            if ball.seq <= conn.last_sent_seq:
                continue
            await conn.websocket.send_text(ball.model_dump_json())
            conn.last_sent_seq = ball.seq
            cursor = ball.seq
        if len(resp.balls) < REPLAY_CHUNK_SIZE:
            break


async def _drain_buffer_and_go_live(conn: ClientConnection) -> None:
    """Drain buffered live messages strictly after DB replay, then switch to live mode."""
    while not conn.closed:
        if not conn.live_buffer:
            conn.replaying = False
            conn.gap_event.clear()
            return
        seq, raw = conn.live_buffer.popleft()
        if seq is not None:
            if seq <= conn.last_sent_seq:
                continue
            if conn.last_sent_seq > 0 and seq > conn.last_sent_seq + 1:
                await _replay_from_db(conn, conn.last_sent_seq)
                if seq <= conn.last_sent_seq:
                    continue
            conn.last_sent_seq = seq
        await conn.websocket.send_text(raw)


async def _writer_loop(conn: ClientConnection) -> None:
    """Single writer task per socket: drains queue and handles gap-fills."""
    while not conn.closed:
        if conn.slow_consumer:
            await conn.websocket.close(code=1013, reason="Slow consumer")
            conn.closed = True
            return

        if conn.gap_event.is_set():
            conn.replaying = True
            await _replay_from_db(conn, conn.last_sent_seq)
            await _drain_buffer_and_go_live(conn)
            continue

        try:
            raw = await asyncio.wait_for(conn.queue.get(), timeout=0.5)
        except TimeoutError:
            continue

        await conn.websocket.send_text(raw)


async def _ping_loop(conn: ClientConnection) -> None:
    while not conn.closed:
        await asyncio.sleep(PING_INTERVAL_SECONDS)
        if conn.closed:
            return
        if not conn.replaying:
            with contextlib.suppress(asyncio.QueueFull):
                conn.queue.put_nowait(_ping_message())


@router.websocket("/ws")
async def match_ws(
    websocket: WebSocket,
    match_id: str = Query(alias="matchId"),
    since: int | None = Query(default=None),
) -> None:
    if since is not None and since < 0:
        await websocket.close(code=1008, reason="Invalid since parameter")
        return

    factory = get_session_factory()
    async with factory() as session:
        exists = await session.execute(select(Match.id).where(Match.id == match_id))
        if exists.scalar_one_or_none() is None:
            await websocket.close(code=1008, reason="Match not found")
            return

    hub = get_hub()
    # Step 1: accept and register with bounded live buffer BEFORE reading the DB
    await websocket.accept()
    conn = ClientConnection(websocket, match_id, replaying=(since is not None))
    hub.register(conn)

    writer_task: asyncio.Task[None] | None = None
    ping_task: asyncio.Task[None] | None = None

    try:
        # Step 2: replay missed balls in chunks if since was supplied
        if since is not None:
            conn.last_sent_seq = since
            await _replay_from_db(conn, since)
            # Step 3: drain live buffer skipping duplicates, then stay live
            await _drain_buffer_and_go_live(conn)

        writer_task = asyncio.create_task(_writer_loop(conn))
        ping_task = asyncio.create_task(_ping_loop(conn))

        while not conn.closed:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("WebSocket error for match=%s", match_id, exc_info=True)
    finally:
        conn.closed = True
        hub.unregister(conn)
        for task in (writer_task, ping_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
