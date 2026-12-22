"""50-client WebSocket latency and kill/reconnect replay test for Krikbuzz Live.

Run inside Docker network (where `caddy` resolves) or against localhost:
    WS_BASE_URL=ws://caddy/ws HTTP_BASE_URL=http://caddy python /app/load/ws_loadtest.py
"""

import asyncio
import json
import os
import statistics
import time
import urllib.request
from datetime import datetime

import websockets

CLIENTS = int(os.getenv("LOADTEST_CLIENTS", "50"))
MATCH_ID = os.getenv("LOADTEST_MATCH_ID", "demo")
WS_BASE = os.getenv("WS_BASE_URL", "ws://caddy/ws")
HTTP_BASE = os.getenv("HTTP_BASE_URL", "http://caddy")
LIVE_WINDOW_SECONDS = float(os.getenv("LOADTEST_WINDOW_SECONDS", "9.0"))
DISCONNECT_SECONDS = float(os.getenv("LOADTEST_DISCONNECT_SECONDS", "6.0"))


def _get_last_seq() -> int:
    url = f"{HTTP_BASE}/api/matches/{MATCH_ID}"
    with urllib.request.urlopen(url, timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return int(data["lastSeq"])


def _parse_iso_ts(ts: str) -> float:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


async def _run_client(
    client_id: int,
    since: int,
    stop_at: float,
    seqs: list[int],
    latencies_ms: list[float],
    errors: list[str],
) -> None:
    url = f"{WS_BASE}?matchId={MATCH_ID}&since={since}"
    try:
        async with websockets.connect(url, open_timeout=10, ping_interval=None) as ws:
            while time.time() < stop_at:
                timeout = max(0.2, stop_at - time.time())
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
                except TimeoutError:
                    break
                recv_ts = time.time()
                msg = json.loads(raw)
                if msg.get("type") != "ball":
                    continue
                seq = int(msg["seq"])
                seqs.append(seq)
                # Only measure latency on live balls (seq > initial since)
                if seq > since:
                    latencies_ms.append((recv_ts - _parse_iso_ts(msg["ts"])) * 1000.0)
    except Exception as exc:
        errors.append(f"client-{client_id}: {exc}")


def _assert_contiguous_no_dups(label: str, seqs: list[int], start_after: int) -> None:
    if not seqs:
        raise AssertionError(f"{label}: received 0 balls")
    if seqs != sorted(seqs):
        raise AssertionError(f"{label}: out-of-order seqs: {seqs[:10]}...")
    if len(seqs) != len(set(seqs)):
        raise AssertionError(f"{label}: duplicate seqs detected: {seqs}")
    if seqs[0] != start_after + 1:
        raise AssertionError(f"{label}: expected first seq {start_after + 1}, got {seqs[0]}")
    expected = list(range(seqs[0], seqs[-1] + 1))
    if seqs != expected:
        raise AssertionError(f"{label}: gap detected! got={seqs} expected={expected}")


async def main() -> None:
    start_seq = _get_last_seq()
    print(f"Starting {CLIENTS}-client live test on match={MATCH_ID} from since={start_seq}")

    # Phase A: 50 concurrent live clients
    seqs_by_client: list[list[int]] = [[] for _ in range(CLIENTS)]
    latencies_ms: list[float] = []
    errors: list[str] = []

    stop_a = time.time() + LIVE_WINDOW_SECONDS
    await asyncio.gather(
        *[
            _run_client(i, start_seq, stop_a, seqs_by_client[i], latencies_ms, errors)
            for i in range(CLIENTS)
        ]
    )
    if errors:
        raise RuntimeError(f"Live phase errors ({len(errors)}): {errors[:5]}")

    for i, seqs in enumerate(seqs_by_client):
        _assert_contiguous_no_dups(f"live-client-{i}", seqs, start_seq)

    latencies_sorted = sorted(latencies_ms)
    p50 = statistics.median(latencies_sorted)
    p95 = latencies_sorted[min(len(latencies_sorted) - 1, int(len(latencies_sorted) * 0.95))]
    max_lat = latencies_sorted[-1]
    min_balls = min(len(s) for s in seqs_by_client)
    print(
        f"LIVE PASS: clients={CLIENTS} min_balls={min_balls} "
        f"p50={p50:.1f}ms p95={p95:.1f}ms max={max_lat:.1f}ms"
    )
    if p95 >= 1000.0 or max_lat >= 1000.0:
        raise AssertionError(f"Latency target breached: p95={p95:.1f}ms max={max_lat:.1f}ms")

    # Phase B: Kill half the clients, wait for new balls, reconnect with last_seq
    half = CLIENTS // 2
    saved_last_seq = [seqs_by_client[i][-1] for i in range(half)]
    print(f"Simulating disconnect for {half} clients for {DISCONNECT_SECONDS:.1f}s...")
    await asyncio.sleep(DISCONNECT_SECONDS)

    reconn_seqs: list[list[int]] = [[] for _ in range(half)]
    reconn_lat: list[float] = []
    reconn_errors: list[str] = []
    stop_b = time.time() + 5.0
    await asyncio.gather(
        *[
            _run_client(i, saved_last_seq[i], stop_b, reconn_seqs[i], reconn_lat, reconn_errors)
            for i in range(half)
        ]
    )
    if reconn_errors:
        raise RuntimeError(f"Reconnect errors ({len(reconn_errors)}): {reconn_errors[:5]}")

    for i in range(half):
        _assert_contiguous_no_dups(f"reconnect-client-{i}", reconn_seqs[i], saved_last_seq[i])

    min_replayed = min(len(s) for s in reconn_seqs)
    print(f"RECONNECT PASS: clients={half} min_missed_plus_live={min_replayed} (0 gaps, 0 dups)")


if __name__ == "__main__":
    asyncio.run(main())
