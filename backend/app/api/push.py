"""Opt-in Web Push subscription endpoints and VAPID public-key discovery."""

from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.models.push_subscription import PushSubscription

router = APIRouter(prefix="/push", tags=["push"])


class PushSubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=8, max_length=1024)
    keys: dict[str, Any] = Field(default_factory=dict)


class PushPublicKeyResponse(BaseModel):
    publicKey: str
    enabled: bool


@router.get("/public-key", response_model=PushPublicKeyResponse)
async def get_vapid_public_key() -> PushPublicKeyResponse:
    settings = get_settings()
    enabled = bool(settings.vapid_public_key and settings.vapid_private_key)
    return PushPublicKeyResponse(
        publicKey=settings.vapid_public_key if enabled else "",
        enabled=enabled,
    )


@router.post("/subscribe", status_code=status.HTTP_201_CREATED)
async def subscribe_push(
    payload: PushSubscribeRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, str]:
    existing = (
        await session.execute(
            select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint)
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            PushSubscription(
                user_id=user.id,
                endpoint=payload.endpoint,
                keys=payload.keys,
            )
        )
    else:
        existing.user_id = user.id
        existing.keys = payload.keys
    await session.commit()
    return {"status": "subscribed"}


@router.delete("/subscribe")
async def unsubscribe_push(
    payload: PushSubscribeRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, str]:
    await session.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user.id,
            PushSubscription.endpoint == payload.endpoint,
        )
    )
    await session.commit()
    return {"status": "unsubscribed"}
