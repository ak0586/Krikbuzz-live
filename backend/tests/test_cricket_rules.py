import random

from app.services.cricket_rules import (
    BallRecord,
    DeliveryOutcome,
    InningsState,
    apply_delivery,
    compute_run_rate,
    format_overs,
    sample_delivery,
)

TEAM_A = list(range(1, 12))
TEAM_B = list(range(101, 112))
BOWLERS_A = [6, 7, 8, 9, 10, 11]
BOWLERS_B = [106, 107, 108, 109, 110, 111]


def _initial_state() -> InningsState:
    return InningsState(
        cycle=1,
        innings=1,
        over=1,
        legal_balls=0,
        runs=0,
        wickets=0,
        striker_id=TEAM_A[0],
        non_striker_id=TEAM_A[1],
        bowler_id=BOWLERS_B[0],
        next_seq=1,
        target=None,
    )


def test_format_overs_and_run_rate() -> None:
    assert format_overs(0) == "0.0"
    assert format_overs(5) == "0.5"
    assert format_overs(6) == "1.0"
    assert format_overs(23) == "3.5"
    assert compute_run_rate(0, 0) == 0.0
    assert compute_run_rate(36, 18) == 12.0
    assert compute_run_rate(38, 21) == 10.86


def test_wide_and_noball_are_illegal_extras() -> None:
    state = _initial_state()
    res_wide = apply_delivery(
        state,
        DeliveryOutcome(extras=1, extra_type="wide"),
        batting_order=TEAM_A,
        next_batting_order=TEAM_B,
        bowlers=BOWLERS_B,
        next_bowlers=BOWLERS_A,
        dismissed_ids=set(),
    )
    assert res_wide.ball.is_legal is False
    assert res_wide.ball.extras == 1
    assert res_wide.next_state.legal_balls == 0
    assert res_wide.next_state.runs == 1
    assert res_wide.next_state.striker_id == TEAM_A[0]  # no strike swap on penalty wide

    res_nb = apply_delivery(
        res_wide.next_state,
        DeliveryOutcome(runs_bat=4, extras=1, extra_type="noball"),
        batting_order=TEAM_A,
        next_batting_order=TEAM_B,
        bowlers=BOWLERS_B,
        next_bowlers=BOWLERS_A,
        dismissed_ids=set(),
    )
    assert res_nb.ball.is_legal is False
    assert res_nb.next_state.legal_balls == 0
    assert res_nb.next_state.runs == 6
    assert res_nb.next_state.next_seq == 3


def test_byes_and_legbyes_are_legal_and_rotate_on_odd() -> None:
    state = _initial_state()
    res = apply_delivery(
        state,
        DeliveryOutcome(extras=1, extra_type="legbye"),
        batting_order=TEAM_A,
        next_batting_order=TEAM_B,
        bowlers=BOWLERS_B,
        next_bowlers=BOWLERS_A,
        dismissed_ids=set(),
    )
    assert res.ball.is_legal is True
    assert res.next_state.legal_balls == 1
    assert res.next_state.runs == 1
    assert res.next_state.striker_id == TEAM_A[1]
    assert res.next_state.non_striker_id == TEAM_A[0]


def test_over_end_rotates_strike_and_changes_bowler() -> None:
    state = _initial_state()
    dismissed: set[int] = set()
    for _ in range(5):
        res = apply_delivery(
            state,
            DeliveryOutcome(runs_bat=0),
            batting_order=TEAM_A,
            next_batting_order=TEAM_B,
            bowlers=BOWLERS_B,
            next_bowlers=BOWLERS_A,
            dismissed_ids=dismissed,
        )
        state = res.next_state
    prev_bowler = state.bowler_id
    # Single on ball 6 swaps strike once for the odd run and once for over end -> same striker
    res6 = apply_delivery(
        state,
        DeliveryOutcome(runs_bat=1),
        batting_order=TEAM_A,
        next_batting_order=TEAM_B,
        bowlers=BOWLERS_B,
        next_bowlers=BOWLERS_A,
        dismissed_ids=dismissed,
    )
    assert res6.over_ended is True
    assert res6.next_state.over == 2
    assert res6.next_state.striker_id == TEAM_A[0]
    assert res6.next_state.bowler_id != prev_bowler


def test_full_cycle_totals_match_sum_of_balls_and_seq_never_resets() -> None:
    rng = random.Random(42)
    state = _initial_state()
    balls: list[BallRecord] = []
    dismissed_by_innings: dict[tuple[int, int], set[int]] = {}
    prev_bowler_by_over: dict[tuple[int, int, int], int] = {}

    cycles_completed = 0
    while cycles_completed < 1:
        key = (state.cycle, state.innings)
        dismissed = dismissed_by_innings.setdefault(key, set())
        if state.innings == 1:
            bat, next_bat, bowl, next_bowl = TEAM_A, TEAM_B, BOWLERS_B, BOWLERS_A
        else:
            bat, next_bat, bowl, next_bowl = TEAM_B, TEAM_A, BOWLERS_A, BOWLERS_B

        over_key = (state.cycle, state.innings, state.over)
        if over_key not in prev_bowler_by_over:
            prev_over_key = (state.cycle, state.innings, state.over - 1)
            if prev_over_key in prev_bowler_by_over:
                assert state.bowler_id != prev_bowler_by_over[prev_over_key]
            prev_bowler_by_over[over_key] = state.bowler_id

        res = apply_delivery(
            state,
            sample_delivery(rng),
            batting_order=bat,
            next_batting_order=next_bat,
            bowlers=bowl,
            next_bowlers=next_bowl,
            dismissed_ids=dismissed,
        )
        balls.append(res.ball)
        if res.ball.out_player_id is not None:
            dismissed.add(res.ball.out_player_id)
        if res.cycle_ended:
            cycles_completed += 1
        state = res.next_state

    # Verify seq strictly increases from 1..N with zero gaps or resets
    assert [b.seq for b in balls] == list(range(1, len(balls) + 1))
    assert state.cycle == 2
    assert state.innings == 1
    assert state.next_seq == len(balls) + 1

    # Verify totals equal sum of balls for each innings
    for inn in (1, 2):
        inn_balls = [b for b in balls if b.cycle == 1 and b.innings == inn]
        assert inn_balls
        last = inn_balls[-1]
        assert last.score_runs == sum(b.runs_bat + b.extras for b in inn_balls)
        assert last.score_wickets == sum(1 for b in inn_balls if b.wicket_type is not None)
        assert last.score_legal_balls == sum(1 for b in inn_balls if b.is_legal)
        assert last.score_legal_balls <= 120
        assert last.score_wickets <= 10
