"""In-process WebSocket hub backed by Redis pub/sub fan-out."""

import asyncio
import contextlib
import json
import logging
from collections import defaultdict, deque
from typing import Any

from fastapi import WebSocket
from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)

LIVE_BUFFER_MAX = 1000
QUEUE_MAX = 1000


class ClientConnection:
    """State for a single connected WebSocket client."""

    def __init__(self, websocket: WebSocket, match_id: str, *, replaying: bool) -> None:
        self.websocket = websocket
        self.match_id = match_id
        self.replaying = replaying
        self.last_sent_seq: int = 0
        self.live_buffer: deque[tuple[int | None, str]] = deque(maxlen=LIVE_BUFFER_MAX)
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=QUEUE_MAX)
        self.gap_event = asyncio.Event()
        self.slow_consumer = False
        self.closed = False

    def enqueue(self, raw: str, seq: int | None = None) -> bool:
        """Queue a pre-serialized message without blocking the fan-out loop."""
        if self.closed:
            return False
        if self.replaying:
            if len(self.live_buffer) >= LIVE_BUFFER_MAX:
                self.slow_consumer = True
                return False
            self.live_buffer.append((seq, raw))
            return True
        if seq is not None:
            if seq <= self.last_sent_seq:
                return True
            if self.last_sent_seq > 0 and seq > self.last_sent_seq + 1:
                # Gap detected (e.g. Redis dropped a message).
                # Switch into replay/buffer mode so the gap-fill task sends missing DB rows
                # strictly before this live message.
                self.replaying = True
                if len(self.live_buffer) >= LIVE_BUFFER_MAX:
                    self.slow_consumer = True
                    return False
                self.live_buffer.append((seq, raw))
                self.gap_event.set()
                return True
            self.last_sent_seq = seq
        try:
            self.queue.put_nowait(raw)
            return True
        except asyncio.QueueFull:
            self.slow_consumer = True
            return False


def _extract_ball_seq(raw: str) -> int | None:
    try:
        parsed: dict[str, Any] = json.loads(raw)
    except ValueError:
        return None
    if parsed.get("type") == "ball" and isinstance(parsed.get("seq"), int):
        return int(parsed["seq"])
    return None


class MatchHub:
    """Tracks connected WebSockets per match and fans out Redis pub/sub messages."""

    def __init__(self) -> None:
        self._connections: dict[str, set[ClientConnection]] = defaultdict(set)
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def register(self, conn: ClientConnection) -> None:
        self._connections[conn.match_id].add(conn)

    def unregister(self, conn: ClientConnection) -> None:
        conn.closed = True
        conns = self._connections.get(conn.match_id)
        if conns is not None:
            conns.discard(conn)
            if not conns:
                del self._connections[conn.match_id]

    def fan_out(self, match_id: str, raw: str, seq: int | None = None) -> int:
        """Broadcast a single serialized message to all connections for match_id."""
        conns = self._connections.get(match_id)
        if not conns:
            return 0
        delivered = 0
        for conn in list(conns):
            if conn.enqueue(raw, seq=seq):
                delivered += 1
        return delivered

    def trigger_gap_fill_all(self) -> None:
        for conns in self._connections.values():
            for conn in conns:
                if not conn.replaying and conn.last_sent_seq > 0:
                    conn.gap_event.set()

    def connection_count(self, match_id: str | None = None) -> int:
        if match_id is not None:
            return len(self._connections.get(match_id, ()))
        return sum(len(s) for s in self._connections.values())

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._redis_listener(), name="match-hub-redis")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _redis_listener(self) -> None:
        settings = get_settings()
        has_connected_once = False
        while not self._stop_event.is_set():
            client: Redis | None = None
            pubsub = None
            try:
                redis_conn = Redis.from_url(settings.redis_url, decode_responses=True)
                client = redis_conn
                pubsub = redis_conn.pubsub()
                await pubsub.psubscribe("match:*")
                logger.info("MatchHub subscribed to Redis channel pattern match:*")
                if has_connected_once:
                    logger.info("Redis reconnected; triggering gap-fill for active sockets")
                    self.trigger_gap_fill_all()
                has_connected_once = True

                while not self._stop_event.is_set():
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=1.0,
                    )
                    if message is None:
                        continue
                    channel = message.get("channel")
                    data = message.get("data")
                    if not isinstance(channel, str) or not isinstance(data, str):
                        continue
                    if not channel.startswith("match:"):
                        continue
                    match_id = channel.split("match:", 1)[1]
                    seq = _extract_ball_seq(data)
                    self.fan_out(match_id, data, seq=seq)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("MatchHub Redis listener error; reconnecting in 1s")
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop_event.wait(), timeout=1.0)
            finally:
                if pubsub is not None:
                    with contextlib.suppress(Exception):
                        await pubsub.aclose()
                if client is not None:
                    with contextlib.suppress(Exception):
                        await client.aclose()


_hub: MatchHub | None = None


def get_hub() -> MatchHub:
    global _hub
    if _hub is None:
        _hub = MatchHub()
    return _hub
