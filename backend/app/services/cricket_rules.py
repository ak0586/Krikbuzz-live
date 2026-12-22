"""Pure cricket rules engine — zero I/O, fully deterministic and unit-testable."""

import random
from dataclasses import dataclass
from typing import Literal

MAX_OVERS = 20
MAX_LEGAL_BALLS = MAX_OVERS * 6
MAX_WICKETS = 10

ExtraType = Literal["wide", "noball", "bye", "legbye"]
WicketType = Literal["bowled", "caught", "lbw", "run_out", "stumped"]
OutBatterRole = Literal["striker", "non_striker"]


@dataclass(frozen=True)
class DeliveryOutcome:
    runs_bat: int = 0
    extras: int = 0
    extra_type: ExtraType | None = None
    wicket_type: WicketType | None = None
    out_batter: OutBatterRole | None = None

    @property
    def is_legal(self) -> bool:
        return self.extra_type not in ("wide", "noball")

    @property
    def total_runs(self) -> int:
        return self.runs_bat + self.extras


@dataclass(frozen=True)
class InningsState:
    cycle: int
    innings: int
    over: int
    legal_balls: int
    runs: int
    wickets: int
    striker_id: int
    non_striker_id: int
    bowler_id: int
    next_seq: int
    target: int | None


@dataclass(frozen=True)
class BallRecord:
    seq: int
    cycle: int
    innings: int
    over: int
    ball: int
    batter_id: int
    bowler_id: int
    runs_bat: int
    extras: int
    extra_type: ExtraType | None
    is_legal: bool
    wicket_type: WicketType | None
    out_player_id: int | None
    score_runs: int
    score_wickets: int
    score_legal_balls: int


@dataclass(frozen=True)
class TransitionResult:
    ball: BallRecord
    next_state: InningsState
    innings_ended: bool
    cycle_ended: bool
    over_ended: bool


def format_overs(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def compute_run_rate(runs: int, legal_balls: int) -> float:
    if legal_balls <= 0:
        return 0.0
    return round((runs * 6) / legal_balls, 2)


def _runs_for_strike_rotation(outcome: DeliveryOutcome) -> int:
    if outcome.extra_type in (None, "noball"):
        return outcome.runs_bat
    if outcome.extra_type in ("bye", "legbye"):
        return outcome.extras
    # wide: penalty run (1) does not rotate strike; additional runs run do
    return max(0, outcome.extras - 1)


def _pick_next_bowler(current_bowler_id: int, bowlers: list[int]) -> int:
    if not bowlers:
        return current_bowler_id
    candidates = [bid for bid in bowlers if bid != current_bowler_id]
    if not candidates:
        return current_bowler_id
    try:
        idx = bowlers.index(current_bowler_id)
    except ValueError:
        return candidates[0]
    for offset in range(1, len(bowlers)):
        candidate = bowlers[(idx + offset) % len(bowlers)]
        if candidate != current_bowler_id:
            return candidate
    return candidates[0]


def _pick_next_batter(
    batting_order: list[int],
    used_batters: set[int],
    fallback: int,
) -> int:
    for pid in batting_order:
        if pid not in used_batters:
            return pid
    return fallback


def apply_delivery(
    state: InningsState,
    outcome: DeliveryOutcome,
    *,
    batting_order: list[int],
    next_batting_order: list[int],
    bowlers: list[int],
    next_bowlers: list[int],
    dismissed_ids: set[int],
) -> TransitionResult:
    """Apply a single delivery to the current innings state without any I/O."""
    is_legal = outcome.is_legal
    over_num = (state.legal_balls // 6) + 1
    ball_num = (state.legal_balls % 6) + 1

    new_runs = state.runs + outcome.total_runs
    new_legal_balls = state.legal_balls + (1 if is_legal else 0)
    new_wickets = state.wickets + (1 if outcome.wicket_type is not None else 0)

    out_player_id: int | None = None
    if outcome.wicket_type is not None:
        if outcome.out_batter == "non_striker":
            out_player_id = state.non_striker_id
        else:
            out_player_id = state.striker_id

    ball = BallRecord(
        seq=state.next_seq,
        cycle=state.cycle,
        innings=state.innings,
        over=over_num,
        ball=ball_num,
        batter_id=state.striker_id,
        bowler_id=state.bowler_id,
        runs_bat=outcome.runs_bat,
        extras=outcome.extras,
        extra_type=outcome.extra_type,
        is_legal=is_legal,
        wicket_type=outcome.wicket_type,
        out_player_id=out_player_id,
        score_runs=new_runs,
        score_wickets=new_wickets,
        score_legal_balls=new_legal_balls,
    )

    target_chased = state.target is not None and new_runs >= state.target
    innings_ended = (
        new_wickets >= MAX_WICKETS or new_legal_balls >= MAX_LEGAL_BALLS or target_chased
    )
    over_ended = is_legal and (new_legal_balls % 6 == 0)

    if innings_ended:
        cycle_ended = state.innings == 2
        next_cycle = state.cycle + 1 if cycle_ended else state.cycle
        next_innings = 1 if cycle_ended else 2
        next_target = None if cycle_ended else new_runs + 1
        next_state = InningsState(
            cycle=next_cycle,
            innings=next_innings,
            over=1,
            legal_balls=0,
            runs=0,
            wickets=0,
            striker_id=next_batting_order[0],
            non_striker_id=next_batting_order[1],
            bowler_id=next_bowlers[0],
            next_seq=state.next_seq + 1,
            target=next_target,
        )
        return TransitionResult(
            ball=ball,
            next_state=next_state,
            innings_ended=True,
            cycle_ended=cycle_ended,
            over_ended=over_ended,
        )

    striker_id = state.striker_id
    non_striker_id = state.non_striker_id
    bowler_id = state.bowler_id

    if out_player_id is not None:
        used = dismissed_ids | {state.striker_id, state.non_striker_id, out_player_id}
        replacement = _pick_next_batter(batting_order, used, state.striker_id)
        if out_player_id == striker_id:
            striker_id = replacement
        else:
            non_striker_id = replacement

    # Strike rotation on odd runs run
    if _runs_for_strike_rotation(outcome) % 2 == 1:
        striker_id, non_striker_id = non_striker_id, striker_id

    next_over = (new_legal_balls // 6) + 1
    if over_ended:
        striker_id, non_striker_id = non_striker_id, striker_id
        bowler_id = _pick_next_bowler(bowler_id, bowlers)

    next_state = InningsState(
        cycle=state.cycle,
        innings=state.innings,
        over=next_over,
        legal_balls=new_legal_balls,
        runs=new_runs,
        wickets=new_wickets,
        striker_id=striker_id,
        non_striker_id=non_striker_id,
        bowler_id=bowler_id,
        next_seq=state.next_seq + 1,
        target=state.target,
    )
    return TransitionResult(
        ball=ball,
        next_state=next_state,
        innings_ended=False,
        cycle_ended=False,
        over_ended=over_ended,
    )


def sample_delivery(rng: random.Random) -> DeliveryOutcome:
    """Generate a realistic T20 delivery outcome."""
    roll = rng.random()
    if roll < 0.28:
        return DeliveryOutcome(runs_bat=0)
    if roll < 0.60:
        return DeliveryOutcome(runs_bat=1)
    if roll < 0.72:
        return DeliveryOutcome(runs_bat=2)
    if roll < 0.74:
        return DeliveryOutcome(runs_bat=3)
    if roll < 0.85:
        return DeliveryOutcome(runs_bat=4)
    if roll < 0.90:
        return DeliveryOutcome(runs_bat=6)
    if roll < 0.93:
        return DeliveryOutcome(extras=1, extra_type="wide")
    if roll < 0.945:
        return DeliveryOutcome(runs_bat=rng.choice([0, 1, 4]), extras=1, extra_type="noball")
    if roll < 0.955:
        return DeliveryOutcome(extras=rng.choice([1, 2]), extra_type="bye")
    if roll < 0.965:
        return DeliveryOutcome(extras=1, extra_type="legbye")
    wicket_type: WicketType = rng.choice(["caught", "bowled", "lbw", "run_out", "stumped"])
    out_batter: OutBatterRole = (
        rng.choice(["striker", "non_striker"]) if wicket_type == "run_out" else "striker"
    )
    return DeliveryOutcome(wicket_type=wicket_type, out_batter=out_batter)
