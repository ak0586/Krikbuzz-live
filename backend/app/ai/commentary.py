"""Asynchronous ball commentary generator with validation, circuit breaker, and fallback."""

import asyncio
import logging
import time
from typing import Any

from app.ai.grounding import validate_grounded_text
from app.ai.provider import LLMProvider

logger = logging.getLogger(__name__)

MAX_COMMENTARY_LENGTH = 140

COMMENTARY_SYSTEM_PROMPT = (
    "You are a crisp T20 cricket commentator. Write exactly ONE short line (max 140 characters) "
    "describing only the provided ball event. Do NOT invent any statistics, scores, speeds, or "
    "player names not present in the ball JSON. Output plain text only."
)


class CircuitBreaker:
    """Simple async-safe circuit breaker to protect against LLM outages/quotas."""

    def __init__(self, *, failure_threshold: int = 3, reset_seconds: float = 30.0) -> None:
        self._failure_threshold = failure_threshold
        self._reset_seconds = reset_seconds
        self._failures = 0
        self._opened_at: float | None = None

    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        if (time.monotonic() - self._opened_at) >= self._reset_seconds:
            self._opened_at = None
            self._failures = 0
            return False
        return True

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self._failure_threshold:
            self._opened_at = time.monotonic()


def build_template_commentary(ball: dict[str, Any]) -> str:
    """Deterministic grounded one-liner built purely from the ball row."""
    batter = str(ball.get("batter", "Batter"))
    bowler = str(ball.get("bowler", "Bowler"))
    runs = int(ball.get("runs", 0))
    extras = int(ball.get("extras", 0))
    extra_type = ball.get("extraType")
    wicket = ball.get("wicket")
    score = ball.get("score") or {}
    s_runs = score.get("runs", 0)
    s_wkts = score.get("wickets", 0)

    if wicket:
        line = f"WICKET! {batter} out ({wicket}) off {bowler}! Score {s_runs}/{s_wkts}."
    elif extra_type == "wide":
        line = f"Wide ball from {bowler}, {extras} extra run. Score {s_runs}/{s_wkts}."
    elif extra_type == "noball":
        line = f"No-ball from {bowler}! {runs + extras} off it. Score {s_runs}/{s_wkts}."
    elif extra_type in ("bye", "legbye"):
        label = "Bye" if extra_type == "bye" else "Leg-bye"
        line = f"{label}! {extras} taken off {bowler}. Score {s_runs}/{s_wkts}."
    elif runs == 6:
        line = f"SIX! {batter} sends {bowler} over the ropes! {s_runs}/{s_wkts}."
    elif runs == 4:
        line = f"FOUR! Crisp boundary by {batter} off {bowler}. {s_runs}/{s_wkts}."
    elif runs == 0:
        line = f"Dot ball. {bowler} keeps {batter} quiet. {s_runs}/{s_wkts}."
    else:
        word = "run" if runs == 1 else "runs"
        line = f"{batter} picks up {runs} {word} off {bowler}. {s_runs}/{s_wkts}."

    return line[:MAX_COMMENTARY_LENGTH]


def _allowed_numbers_for_ball(ball: dict[str, Any]) -> set[int]:
    score = ball.get("score") or {}
    overs_str = str(score.get("overs", "0.0"))
    allowed: set[int] = {
        int(ball.get("over", 0)),
        int(ball.get("ball", 0)),
        int(ball.get("runs", 0)),
        int(ball.get("extras", 0)),
        int(ball.get("runs", 0)) + int(ball.get("extras", 0)),
        int(score.get("runs", 0)),
        int(score.get("wickets", 0)),
    }
    for part in overs_str.split("."):
        if part.isdigit():
            allowed.add(int(part))
    return allowed


def should_use_llm_for_ball(ball: dict[str, Any], commentary_mode: str) -> bool:
    """Return True if this delivery should call the LLM under the configured mode."""
    mode = commentary_mode.strip().lower()
    if mode == "all":
        return True
    runs = int(ball.get("runs", 0))
    extras = int(ball.get("extras", 0))
    has_wicket = bool(ball.get("wicket"))
    if mode == "non_dot":
        return not (runs == 0 and extras == 0 and not has_wicket)
    # Default: "big_moments" — fours, sixes, and wickets only (~19.5% of balls)
    return has_wicket or runs >= 4


async def generate_commentary(
    ball: dict[str, Any],
    provider: LLMProvider,
    breaker: CircuitBreaker,
    *,
    timeout_seconds: float = 4.0,
    commentary_mode: str = "big_moments",
) -> tuple[str, str]:
    """Generate commentary; returns (text, source) where source is 'llm' or 'template'."""
    fallback = build_template_commentary(ball)
    if not should_use_llm_for_ball(ball, commentary_mode):
        return fallback, "template"
    if breaker.is_open():
        return fallback, "template"

    allowed_numbers = _allowed_numbers_for_ball(ball)
    user_prompt = (
        f"Ball data: over={ball.get('over')}.{ball.get('ball')}, "
        f"batter={ball.get('batter')}, bowler={ball.get('bowler')}, "
        f"runs_bat={ball.get('runs')}, extras={ball.get('extras')}, "
        f"extra_type={ball.get('extraType')}, wicket={ball.get('wicket')}, "
        f"score={ball.get('score', {}).get('runs')}/{ball.get('score', {}).get('wickets')}"
    )
    try:
        raw = await asyncio.wait_for(
            provider.complete_text(
                COMMENTARY_SYSTEM_PROMPT,
                user_prompt,
                timeout_seconds=timeout_seconds,
            ),
            timeout=timeout_seconds,
        )
        line = " ".join(raw.strip().splitlines()).strip()
        if validate_grounded_text(line, allowed_numbers, max_length=MAX_COMMENTARY_LENGTH):
            breaker.record_success()
            return line, "llm"
        logger.warning("Rejected ungrounded LLM commentary for seq=%s: %r", ball.get("seq"), line)
        return fallback, "template"
    except Exception:
        breaker.record_failure()
        logger.warning(
            "LLM commentary failed/timed out for seq=%s (provider=%s); using template",
            ball.get("seq"),
            provider.name,
        )
        return fallback, "template"
