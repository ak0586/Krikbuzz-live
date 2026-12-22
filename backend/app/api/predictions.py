from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.prediction import LeaderboardResponse, PredictionRequest, PredictionResponse
from app.services.prediction_service import get_leaderboard, submit_prediction

router = APIRouter(prefix="/matches", tags=["predictions"])


@router.post(
    "/{match_id}/predictions",
    response_model=PredictionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_prediction(
    match_id: str,
    payload: PredictionRequest,
    user: CurrentUser,
    session: DbSession,
) -> PredictionResponse:
    return await submit_prediction(session, match_id, user.id, payload)


@router.get("/{match_id}/leaderboard", response_model=LeaderboardResponse)
async def read_leaderboard(
    match_id: str,
    session: DbSession,
) -> LeaderboardResponse:
    return await get_leaderboard(session, match_id)
