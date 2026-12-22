from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.scorecard import ScorecardResponse
from app.services.scorecard_service import get_match_scorecard

router = APIRouter(prefix="/matches", tags=["scorecard"])


@router.get("/{match_id}/scorecard", response_model=ScorecardResponse)
async def read_scorecard(match_id: str, session: DbSession) -> ScorecardResponse:
    return await get_match_scorecard(session, match_id)
