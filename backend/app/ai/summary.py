"""G2 innings summary: code computes 3 grounded highlights; LLM optionally phrases them."""

import asyncio
import logging
from typing import Any

from app.ai.grounding import validate_grounded_text
from app.ai.provider import LLMProvider

logger = logging.getLogger(__name__)

SUMMARY_SYSTEM_PROMPT = (
    "You are a cricket analyst. Phrase the 3 provided innings highlights into a crisp 2-sentence "
    "summary. Use ONLY the exact numbers given in the highlights. Do NOT invent any new numbers "
    "or player names. Output plain text only."
)


def build_template_summary(
    *,
    cycle: int,
    innings: int,
    runs: int,
    wickets: int,
    overs: str,
    highlights: list[dict[str, Any]],
) -> str:
    parts = [f"Innings {innings} (cycle {cycle}) finished at {runs}/{wickets} in {overs} overs."]
    for h in highlights[:3]:
        parts.append(str(h.get("text", "")))
    return " ".join(p for p in parts if p)


def _allowed_numbers_from_highlights(
    runs: int,
    wickets: int,
    overs: str,
    cycle: int,
    innings: int,
    highlights: list[dict[str, Any]],
) -> set[int]:
    allowed = {runs, wickets, cycle, innings}
    for part in overs.split("."):
        if part.isdigit():
            allowed.add(int(part))
    for h in highlights:
        for v in h.values():
            if isinstance(v, int):
                allowed.add(v)
    return allowed


async def generate_innings_summary_text(
    *,
    cycle: int,
    innings: int,
    runs: int,
    wickets: int,
    overs: str,
    highlights: list[dict[str, Any]],
    provider: LLMProvider,
    timeout_seconds: float = 4.0,
) -> str:
    fallback = build_template_summary(
        cycle=cycle,
        innings=innings,
        runs=runs,
        wickets=wickets,
        overs=overs,
        highlights=highlights,
    )
    allowed = _allowed_numbers_from_highlights(runs, wickets, overs, cycle, innings, highlights)
    user_prompt = (
        f"Score: {runs}/{wickets} in {overs} overs (cycle {cycle}, innings {innings}). "
        f"Highlights: {highlights}"
    )
    try:
        raw = await asyncio.wait_for(
            provider.complete_text(
                SUMMARY_SYSTEM_PROMPT,
                user_prompt,
                timeout_seconds=timeout_seconds,
            ),
            timeout=timeout_seconds,
        )
        cleaned = " ".join(raw.strip().splitlines()).strip()
        if validate_grounded_text(cleaned, allowed, max_length=400):
            return cleaned
        return fallback
    except Exception:
        return fallback
