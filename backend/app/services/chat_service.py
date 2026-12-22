import json
import logging
from datetime import UTC

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.moderation import moderate_chat_message
from app.ai.provider import LLMProvider
from app.core.config import get_settings
from app.models.chat_message import ChatMessage
from app.models.match import Match
from app.models.user import User
from app.schemas.chat import ChatListResponse, ChatMessageOut, ChatPostRequest
from app.services.rate_limit import check_sliding_window

logger = logging.getLogger(__name__)

CHAT_RATE_LIMIT = 5
CHAT_RATE_WINDOW_SECONDS = 10
CHAT_HISTORY_LIMIT = 50


def _to_chat_out(msg: ChatMessage, user_name: str) -> ChatMessageOut:
    ts = msg.created_at.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return ChatMessageOut(
        type="chat",
        id=msg.id,
        matchId=msg.match_id,
        userId=msg.user_id,
        name=user_name,
        text=msg.text,
        ts=ts,
    )


async def list_recent_chat(session: AsyncSession, match_id: str) -> ChatListResponse:
    exists = await session.execute(select(Match.id).where(Match.id == match_id))
    if exists.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    stmt = (
        select(ChatMessage, User.name)
        .join(User, User.id == ChatMessage.user_id)
        .where(ChatMessage.match_id == match_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(CHAT_HISTORY_LIMIT)
    )
    rows = list((await session.execute(stmt)).all())
    rows.reverse()  # chronological order for UI display
    return ChatListResponse(messages=[_to_chat_out(msg, name) for msg, name in rows])


async def post_chat_message(
    session: AsyncSession,
    *,
    match_id: str,
    user: User,
    payload: ChatPostRequest,
    redis_client: Redis,
    llm_provider: LLMProvider,
) -> ChatMessageOut:
    exists = await session.execute(select(Match.id).where(Match.id == match_id))
    if exists.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    # 1. Atomic Redis Lua sliding window: 5 attempts per 10 s per user per match
    rate_key = f"rl:chat:{match_id}:{user.id}"
    allowed_rate = await check_sliding_window(
        redis_client,
        rate_key,
        limit=CHAT_RATE_LIMIT,
        window_seconds=CHAT_RATE_WINDOW_SECONDS,
    )
    if not allowed_rate:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded: max 5 messages per 10 seconds",
        )

    # 2 & 3. Normalised blocklist + LLM moderation (fail-open with warning if LLM down)
    settings = get_settings()
    allowed_mod, reason = await moderate_chat_message(
        payload.text,
        llm_provider,
        timeout_seconds=settings.moderation_timeout_seconds,
    )
    if not allowed_mod:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Message rejected by moderation: {reason}",
        )

    # 4. Save to Postgres BEFORE publishing to Redis
    msg = ChatMessage(match_id=match_id, user_id=user.id, text=payload.text)
    session.add(msg)
    await session.commit()
    await session.refresh(msg)

    out = _to_chat_out(msg, user.name)
    try:
        await redis_client.publish(f"match:{match_id}", json.dumps(out.model_dump(mode="json")))
    except Exception:
        logger.exception("Failed to publish chat message id=%s to Redis", msg.id)

    return out
