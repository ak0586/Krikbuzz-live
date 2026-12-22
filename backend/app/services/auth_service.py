import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest, UserPublic


async def signup_user(session: AsyncSession, payload: SignupRequest) -> AuthResponse:
    """Register a new user. Always assigns role='fan' regardless of input."""
    existing = await session.execute(
        select(User.id).where(func.lower(User.email) == payload.email)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )

    user = User(
        email=payload.email,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role="fan",
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        ) from exc

    await session.refresh(user)
    token = create_access_token(user.id, user.role)
    return AuthResponse(token=token, user=UserPublic.model_validate(user))


async def login_user(session: AsyncSession, payload: LoginRequest) -> AuthResponse:
    """Authenticate an existing user and issue a short-lived Bearer JWT."""
    result = await session.execute(
        select(User).where(func.lower(User.email) == payload.email)
    )
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user.id, user.role)
    return AuthResponse(token=token, user=UserPublic.model_validate(user))


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()
