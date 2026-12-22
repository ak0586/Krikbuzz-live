import json
from typing import Any

from app.realtime.hub import ClientConnection, MatchHub, _extract_ball_seq


class _DummyWebSocket:
    pass


def _ball(seq: int) -> str:
    return json.dumps({"type": "ball", "seq": seq, "matchId": "demo"})


def test_extract_ball_seq() -> None:
    assert _extract_ball_seq(_ball(42)) == 42
    assert _extract_ball_seq(json.dumps({"type": "chat", "text": "hi"})) is None
    assert _extract_ball_seq(json.dumps({"type": "ping", "ts": "now"})) is None
    assert _extract_ball_seq("not-json") is None


def test_replay_buffer_and_dedup() -> None:
    hub = MatchHub()
    ws: Any = _DummyWebSocket()
    conn = ClientConnection(ws, "demo", replaying=True)
    conn.last_sent_seq = 5
    hub.register(conn)

    # Live messages during replay go into live_buffer, not queue
    assert hub.fan_out("demo", _ball(5), seq=5) == 1
    assert hub.fan_out("demo", _ball(6), seq=6) == 1
    assert conn.queue.empty()
    assert list(conn.live_buffer) == [(5, _ball(5)), (6, _ball(6))]

    hub.unregister(conn)
    assert hub.connection_count("demo") == 0


def test_live_gap_detection_switches_to_replay_and_buffers() -> None:
    ws: Any = _DummyWebSocket()
    conn = ClientConnection(ws, "demo", replaying=False)
    conn.last_sent_seq = 10

    # Normal next ball delivers immediately
    assert conn.enqueue(_ball(11), seq=11) is True
    assert conn.last_sent_seq == 11
    assert conn.queue.qsize() == 1
    assert conn.gap_event.is_set() is False

    # Duplicate ball ignored
    assert conn.enqueue(_ball(11), seq=11) is True
    assert conn.queue.qsize() == 1

    # Gap (seq=13 when last_sent=11) switches to replay mode and buffers 13
    assert conn.enqueue(_ball(13), seq=13) is True
    assert conn.last_sent_seq == 11  # NOT advanced past gap!
    assert conn.replaying is True
    assert conn.gap_event.is_set() is True
    assert list(conn.live_buffer) == [(13, _ball(13))]
    assert conn.queue.qsize() == 1  # 13 was NOT sent out of order
