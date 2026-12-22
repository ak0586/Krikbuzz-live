"""Compute full batting & bowling scorecard strictly from stored Postgres balls."""

from collections import defaultdict

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ball import Ball
from app.models.match import Match, MatchState, Player
from app.schemas.scorecard import (
    BatterScoreRow,
    BowlerScoreRow,
    ExtrasBreakdown,
    InningsScorecard,
    ScorecardResponse,
)
from app.services.cricket_rules import compute_run_rate, format_overs


async def get_match_scorecard(session: AsyncSession, match_id: str) -> ScorecardResponse:
    match = await session.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    state = await session.get(MatchState, match_id)
    if state is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match state not found")

    players = list(
        (
            await session.execute(
                select(Player)
                .where(Player.match_id == match_id)
                .order_by(Player.team, Player.batting_order)
            )
        )
        .scalars()
        .all()
    )
    player_names = {p.id: p.name for p in players}
    batting_order_map = {p.id: p.batting_order for p in players}

    balls = list(
        (
            await session.execute(
                select(Ball)
                .where(Ball.match_id == match_id, Ball.cycle == state.cycle)
                .order_by(Ball.seq.asc())
            )
        )
        .scalars()
        .all()
    )

    balls_by_innings: dict[int, list[Ball]] = defaultdict(list)
    for b in balls:
        balls_by_innings[b.innings].append(b)

    innings_cards: list[InningsScorecard] = []
    for inn in sorted(balls_by_innings.keys()):
        inn_balls = balls_by_innings[inn]
        team = match.team_a if inn == 1 else match.team_b

        bat_runs: dict[int, int] = defaultdict(int)
        bat_balls: dict[int, int] = defaultdict(int)
        bat_fours: dict[int, int] = defaultdict(int)
        bat_sixes: dict[int, int] = defaultdict(int)
        bat_dismissal: dict[int, str] = {}
        bat_order_seen: list[int] = []

        bowl_legal: dict[int, int] = defaultdict(int)
        bowl_runs: dict[int, int] = defaultdict(int)
        bowl_wkts: dict[int, int] = defaultdict(int)
        bowl_order_seen: list[int] = []

        wides = noballs = byes = legbyes = 0
        total_runs = total_wickets = total_legal = 0

        for b in inn_balls:
            if b.batter_id not in bat_order_seen:
                bat_order_seen.append(b.batter_id)
            if b.bowler_id not in bowl_order_seen:
                bowl_order_seen.append(b.bowler_id)

            bat_runs[b.batter_id] += b.runs_bat
            if b.extra_type != "wide":
                bat_balls[b.batter_id] += 1
            if b.runs_bat == 4:
                bat_fours[b.batter_id] += 1
            elif b.runs_bat == 6:
                bat_sixes[b.batter_id] += 1

            if b.wicket_type is not None:
                total_wickets += 1
                out_pid = b.out_player_id if b.out_player_id is not None else b.batter_id
                if out_pid not in bat_order_seen:
                    bat_order_seen.append(out_pid)
                bat_dismissal[out_pid] = b.wicket_type.replace("_", " ")
                if b.wicket_type != "run_out":
                    bowl_wkts[b.bowler_id] += 1

            if b.is_legal:
                bowl_legal[b.bowler_id] += 1
                total_legal += 1

            # Byes and leg-byes are team extras, not charged to the bowler
            if b.extra_type in ("bye", "legbye"):
                bowl_runs[b.bowler_id] += b.runs_bat
            else:
                bowl_runs[b.bowler_id] += b.runs_bat + b.extras

            if b.extra_type == "wide":
                wides += b.extras
            elif b.extra_type == "noball":
                noballs += b.extras
            elif b.extra_type == "bye":
                byes += b.extras
            elif b.extra_type == "legbye":
                legbyes += b.extras

            total_runs += b.runs_bat + b.extras

        bat_order_seen.sort(key=lambda pid: batting_order_map.get(pid, 999))
        batting_rows = [
            BatterScoreRow(
                playerId=pid,
                name=player_names.get(pid, "Unknown"),
                runs=bat_runs[pid],
                balls=bat_balls[pid],
                fours=bat_fours[pid],
                sixes=bat_sixes[pid],
                strikeRate=round((bat_runs[pid] * 100.0) / bat_balls[pid], 1)
                if bat_balls[pid] > 0
                else 0.0,
                isOut=pid in bat_dismissal,
                dismissal=bat_dismissal.get(pid, "not out"),
            )
            for pid in bat_order_seen
        ]

        bowling_rows = [
            BowlerScoreRow(
                playerId=pid,
                name=player_names.get(pid, "Unknown"),
                overs=format_overs(bowl_legal[pid]),
                runs=bowl_runs[pid],
                wickets=bowl_wkts[pid],
                economy=compute_run_rate(bowl_runs[pid], bowl_legal[pid]),
            )
            for pid in bowl_order_seen
        ]

        innings_cards.append(
            InningsScorecard(
                innings=inn,
                team=team,
                runs=total_runs,
                wickets=total_wickets,
                overs=format_overs(total_legal),
                runRate=compute_run_rate(total_runs, total_legal),
                extras=ExtrasBreakdown(
                    total=wides + noballs + byes + legbyes,
                    wides=wides,
                    noballs=noballs,
                    byes=byes,
                    legbyes=legbyes,
                ),
                batting=batting_rows,
                bowling=bowling_rows,
            )
        )

    return ScorecardResponse(matchId=match_id, cycle=state.cycle, innings=innings_cards)
