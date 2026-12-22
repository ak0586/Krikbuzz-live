from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match import Match, MatchState, Player
from app.schemas.match import (
    MatchDetailResponse,
    MatchListResponse,
    MatchSummary,
    OpenPredictionTarget,
    ScoreSnapshot,
)


def format_overs(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def compute_run_rate(runs: int, legal_balls: int) -> float:
    if legal_balls <= 0:
        return 0.0
    return round((runs * 6) / legal_balls, 2)


async def list_matches(session: AsyncSession) -> MatchListResponse:
    result = await session.execute(select(Match).order_by(Match.id))
    matches = [
        MatchSummary(
            id=row.id,
            title=row.title,
            teamA=row.team_a,
            teamB=row.team_b,
            status=row.status,
        )
        for row in result.scalars().all()
    ]
    return MatchListResponse(matches=matches)


async def get_match_detail(session: AsyncSession, match_id: str) -> MatchDetailResponse:
    match_res = await session.execute(select(Match).where(Match.id == match_id))
    match = match_res.scalar_one_or_none()
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found",
        )

    state_res = await session.execute(select(MatchState).where(MatchState.match_id == match_id))
    state = state_res.scalar_one_or_none()
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match state not initialized",
        )

    player_ids = [
        pid for pid in (state.striker_id, state.non_striker_id, state.bowler_id) if pid is not None
    ]
    player_names: dict[int, str] = {}
    if player_ids:
        players_res = await session.execute(select(Player).where(Player.id.in_(player_ids)))
        player_names = {p.id: p.name for p in players_res.scalars().all()}

    # Basic open prediction target for Phase 1 (replaced by shared pure helper in Phase 4)
    open_target = OpenPredictionTarget(
        cycle=state.cycle,
        innings=state.innings,
        over=state.over,
    )

    return MatchDetailResponse(
        id=match.id,
        title=match.title,
        teamA=match.team_a,
        teamB=match.team_b,
        status=match.status,
        cycle=state.cycle,
        innings=state.innings,
        over=state.over,
        score=ScoreSnapshot(
            runs=state.runs,
            wickets=state.wickets,
            overs=format_overs(state.legal_balls),
            runRate=compute_run_rate(state.runs, state.legal_balls),
        ),
        target=state.target,
        paused=state.paused,
        striker=player_names.get(state.striker_id) if state.striker_id is not None else None,
        nonStriker=(
            player_names.get(state.non_striker_id) if state.non_striker_id is not None else None
        ),
        bowler=player_names.get(state.bowler_id) if state.bowler_id is not None else None,
        lastSeq=max(0, state.next_seq - 1),
        openPrediction=open_target,
    )
