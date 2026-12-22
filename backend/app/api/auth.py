from fastapi import APIRouter, status

from app.api.deps import DbSession
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest
from app.services.auth_service import login_user, signup_user

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest, session: DbSession) -> AuthResponse:
    return await signup_user(session, payload)


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, session: DbSession) -> AuthResponse:
    return await login_user(session, payload)
