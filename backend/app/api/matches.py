from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.match import MatchDetailResponse, MatchListResponse
from app.services.match_service import get_match_detail, list_matches

router = APIRouter(prefix="/matches", tags=["matches"])


@router.get("", response_model=MatchListResponse)
async def get_matches(session: DbSession) -> MatchListResponse:
    return await list_matches(session)


@router.get("/{match_id}", response_model=MatchDetailResponse)
async def get_match(match_id: str, session: DbSession) -> MatchDetailResponse:
    return await get_match_detail(session, match_id)
