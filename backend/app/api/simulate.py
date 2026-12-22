from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import AdminUser, DbSession
from app.models.match import MatchState
from app.schemas.simulate import SimulateRequest, SimulateResponse

router = APIRouter(prefix="/matches", tags=["simulate"])


@router.post("/{match_id}/simulate", response_model=SimulateResponse)
async def simulate_match(
    match_id: str,
    _admin: AdminUser,
    session: DbSession,
    payload: SimulateRequest | None = None,
) -> SimulateResponse:
    request = payload or SimulateRequest()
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
    elif request.action == "start":
        state.paused = False
        await session.commit()
        message = "Simulation started"
    else:
        message = "Step accepted (simulator engine arrives in Phase 2)"

    return SimulateResponse(
        matchId=match_id,
        action=request.action,
        paused=state.paused,
        message=message,
    )
