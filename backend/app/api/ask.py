from fastapi import APIRouter

from app.ai.provider import get_llm_provider
from app.api.deps import CurrentUser, DbSession
from app.realtime.redis_client import get_redis_client
from app.schemas.ask import AskRequest, AskResponse
from app.services.ask_service import ask_the_match

router = APIRouter(prefix="/matches", tags=["ask"])


@router.post("/{match_id}/ask", response_model=AskResponse)
async def ask_match(
    match_id: str,
    payload: AskRequest,
    user: CurrentUser,
    session: DbSession,
) -> AskResponse:
    return await ask_the_match(
        session,
        match_id=match_id,
        user=user,
        question=payload.question,
        redis_client=get_redis_client(),
        llm_provider=get_llm_provider(),
    )
