from fastapi import APIRouter, status

from app.ai.provider import get_llm_provider
from app.api.deps import CurrentUser, DbSession
from app.realtime.redis_client import get_redis_client
from app.schemas.chat import ChatListResponse, ChatMessageOut, ChatPostRequest
from app.services.chat_service import list_recent_chat, post_chat_message

router = APIRouter(prefix="/matches", tags=["chat"])


@router.get("/{match_id}/chat", response_model=ChatListResponse)
async def get_chat_messages(match_id: str, session: DbSession) -> ChatListResponse:
    return await list_recent_chat(session, match_id)


@router.post(
    "/{match_id}/chat",
    response_model=ChatMessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_chat_message(
    match_id: str,
    payload: ChatPostRequest,
    user: CurrentUser,
    session: DbSession,
) -> ChatMessageOut:
    return await post_chat_message(
        session,
        match_id=match_id,
        user=user,
        payload=payload,
        redis_client=get_redis_client(),
        llm_provider=get_llm_provider(),
    )
