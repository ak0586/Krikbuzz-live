"""Pure prediction window and scoring rules (zero I/O)."""

from dataclasses import dataclass
from typing import Literal

from app.services.cricket_rules import MAX_OVERS

Bucket = Literal["0-5", "6-10", "11+"]
BUCKETS: tuple[Bucket, ...] = ("0-5", "6-10", "11+")
_BUCKET_INDEX: dict[str, int] = {b: i for i, b in enumerate(BUCKETS)}


@dataclass(frozen=True)
class PredictionTarget:
    cycle: int
    innings: int
    over: int


def compute_open_prediction_target(
    *,
    cycle: int,
    innings: int,
    over: int,
    current_over_started: bool,
) -> PredictionTarget:
    """Resolve the single next over that has not yet had a delivery."""
    if not current_over_started:
        return PredictionTarget(cycle=cycle, innings=innings, over=over)
    if over < MAX_OVERS:
        return PredictionTarget(cycle=cycle, innings=innings, over=over + 1)
    if innings == 1:
        return PredictionTarget(cycle=cycle, innings=2, over=1)
    return PredictionTarget(cycle=cycle + 1, innings=1, over=1)


def bucket_for_runs(runs: int) -> Bucket:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> int:
    """10 for exact bucket, 3 for adjacent bucket, 0 otherwise."""
    actual = bucket_for_runs(actual_runs)
    pred_idx = _BUCKET_INDEX.get(predicted_bucket)
    actual_idx = _BUCKET_INDEX[actual]
    if pred_idx is None:
        return 0
    diff = abs(pred_idx - actual_idx)
    if diff == 0:
        return 10
    if diff == 1:
        return 3
    return 0
