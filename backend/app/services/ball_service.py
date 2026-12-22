from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ball import Ball
from app.models.match import Match, Player
from app.schemas.ball import BallMessage, BallsListResponse
from app.services.simulation_service import build_ball_payload


async def list_balls_since(
    session: AsyncSession,
    match_id: str,
    since: int = 0,
    limit: int | None = None,
) -> BallsListResponse:
    match_exists = await session.execute(select(Match.id).where(Match.id == match_id))
    if match_exists.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found",
        )

    stmt = (
        select(Ball)
        .where(Ball.match_id == match_id, Ball.seq > since)
        .order_by(Ball.seq.asc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)

    result = await session.execute(stmt)
    rows = list(result.scalars().all())
    if not rows:
        return BallsListResponse(balls=[])

    player_ids = {pid for row in rows for pid in (row.batter_id, row.bowler_id)}
    players_res = await session.execute(select(Player).where(Player.id.in_(player_ids)))
    player_names = {p.id: p.name for p in players_res.scalars().all()}

    balls = [
        BallMessage.model_validate(
            build_ball_payload(
                match_id=row.match_id,
                seq=row.seq,
                cycle=row.cycle,
                innings=row.innings,
                over=row.over,
                ball=row.ball,
                batter_name=player_names.get(row.batter_id, "Unknown"),
                bowler_name=player_names.get(row.bowler_id, "Unknown"),
                runs_bat=row.runs_bat,
                extras=row.extras,
                extra_type=row.extra_type,
                is_legal=row.is_legal,
                wicket_type=row.wicket_type,
                score_runs=row.score_runs,
                score_wickets=row.score_wickets,
                score_legal_balls=row.score_legal_balls,
                commentary=row.commentary,
                created_at=row.created_at,
            )
        )
        for row in rows
    ]
    return BallsListResponse(balls=balls)
