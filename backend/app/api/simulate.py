from typing import Any

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import AdminUser, DbSession
from app.models.match import MatchState
from app.realtime.redis_client import get_redis_client
from app.schemas.simulate import SimulateRequest, SimulateResponse
from app.services.simulation_service import step_ball

router = APIRouter(prefix="/matches", tags=["simulate"])


@router.post("/{match_id}/simulate", response_model=SimulateResponse)
async def simulate_match(
    match_id: str,
    _admin: AdminUser,
    session: DbSession,
    payload: SimulateRequest | None = None,
) -> SimulateResponse:
    request = payload or SimulateRequest()
    ball_payload: dict[str, Any] | None = None

    if request.action == "step":
        ball_payload, _innings_ended = await step_ball(
            session,
            match_id,
            redis_client=get_redis_client(),
        )
        paused_res = await session.execute(
            select(MatchState.paused).where(MatchState.match_id == match_id)
        )
        paused = bool(paused_res.scalar_one())
        return SimulateResponse(
            matchId=match_id,
            action=request.action,
            paused=paused,
            message="Ball simulated",
            ball=ball_payload,
        )

    result = await session.execute(
        select(MatchState).where(MatchState.match_id == match_id).with_for_update()
    )
    state = result.scalar_one_or_none()
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found",
        )

    if request.action == "pause":
        state.paused = True
        await session.commit()
        message = "Simulation paused"
    else:
        state.paused = False
        await session.commit()
        message = "Simulation started"

    return SimulateResponse(
        matchId=match_id,
        action=request.action,
        paused=state.paused,
        message=message,
        ball=None,
    )
