from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.schemas.ball import BallsListResponse
from app.services.ball_service import list_balls_since

router = APIRouter(prefix="/matches", tags=["balls"])


@router.get("/{match_id}/balls", response_model=BallsListResponse)
async def get_match_balls(
    match_id: str,
    session: DbSession,
    since: int = Query(default=0, ge=0),
) -> BallsListResponse:
    return await list_balls_since(session, match_id, since=since)
