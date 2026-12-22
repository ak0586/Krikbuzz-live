import uuid

from fastapi import HTTPException, status
from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ball import Ball
from app.models.match import Match, MatchState
from app.models.prediction import Prediction
from app.models.user import User
from app.schemas.prediction import (
    LeaderboardEntry,
    LeaderboardResponse,
    PredictionRequest,
    PredictionResponse,
)
from app.services.prediction_rules import (
    PredictionTarget,
    compute_open_prediction_target,
    score_prediction,
)


async def has_over_started(
    session: AsyncSession,
    match_id: str,
    cycle: int,
    innings: int,
    over: int,
) -> bool:
    result = await session.execute(
        select(Ball.seq)
        .where(
            Ball.match_id == match_id,
            Ball.cycle == cycle,
            Ball.innings == innings,
            Ball.over == over,
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def get_open_prediction_target(
    session: AsyncSession,
    state: MatchState,
) -> PredictionTarget:
    started = await has_over_started(
        session,
        state.match_id,
        state.cycle,
        state.innings,
        state.over,
    )
    return compute_open_prediction_target(
        cycle=state.cycle,
        innings=state.innings,
        over=state.over,
        current_over_started=started,
    )


async def submit_prediction(
    session: AsyncSession,
    match_id: str,
    user_id: uuid.UUID,
    payload: PredictionRequest,
) -> PredictionResponse:
    """Submit a prediction for the open next over inside a FOR SHARE transaction."""
    # Acquire FOR SHARE so the simulator's FOR UPDATE cannot start the over mid-check
    state_res = await session.execute(
        select(MatchState).where(MatchState.match_id == match_id).with_for_update(read=True)
    )
    state = state_res.scalar_one_or_none()
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found",
        )

    open_target = await get_open_prediction_target(session, state)
    if payload.innings != open_target.innings or payload.over != open_target.over:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Prediction locked or not open. Next open over is "
                f"innings {open_target.innings}, over {open_target.over}"
            ),
        )

    prediction = Prediction(
        match_id=match_id,
        user_id=user_id,
        cycle=open_target.cycle,
        innings=open_target.innings,
        over=open_target.over,
        bucket=payload.bucket,
        points=None,
    )
    session.add(prediction)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already submitted a prediction for this over",
        ) from exc

    await session.refresh(prediction)
    return PredictionResponse(
        id=prediction.id,
        matchId=prediction.match_id,
        cycle=prediction.cycle,
        innings=prediction.innings,
        over=prediction.over,
        bucket=prediction.bucket,
        points=prediction.points,
    )


async def score_over_predictions(
    session: AsyncSession,
    *,
    match_id: str,
    cycle: int,
    innings: int,
    over: int,
    innings_ended: bool,
) -> int:
    """Idempotently score predictions for a completed over (and void unstarted overs on end).

    Returns number of prediction rows updated.
    """
    runs_res = await session.execute(
        select(func.coalesce(func.sum(Ball.runs_bat + Ball.extras), 0)).where(
            Ball.match_id == match_id,
            Ball.cycle == cycle,
            Ball.innings == innings,
            Ball.over == over,
        )
    )
    actual_runs = int(runs_res.scalar_one())

    # Compute points in SQL CASE expression with WHERE points IS NULL for idempotency
    pts_0_5 = score_prediction("0-5", actual_runs)
    pts_6_10 = score_prediction("6-10", actual_runs)
    pts_11_plus = score_prediction("11+", actual_runs)

    points_expr = case(
        (Prediction.bucket == "0-5", pts_0_5),
        (Prediction.bucket == "6-10", pts_6_10),
        (Prediction.bucket == "11+", pts_11_plus),
        else_=0,
    )

    score_res = await session.execute(
        update(Prediction)
        .where(
            Prediction.match_id == match_id,
            Prediction.cycle == cycle,
            Prediction.innings == innings,
            Prediction.over == over,
            Prediction.points.is_(None),
        )
        .values(points=points_expr)
    )
    updated = int(score_res.rowcount or 0)

    if innings_ended:
        void_res = await session.execute(
            update(Prediction)
            .where(
                Prediction.match_id == match_id,
                Prediction.cycle == cycle,
                Prediction.innings == innings,
                Prediction.over > over,
                Prediction.points.is_(None),
            )
            .values(points=0)
        )
        updated += int(void_res.rowcount or 0)

    return updated


async def get_leaderboard(session: AsyncSession, match_id: str) -> LeaderboardResponse:
    exists = await session.execute(select(Match.id).where(Match.id == match_id))
    if exists.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found",
        )

    stmt = (
        select(
            User.id,
            User.name,
            func.coalesce(func.sum(Prediction.points), 0).label("total_points"),
        )
        .join(Prediction, Prediction.user_id == User.id)
        .where(
            Prediction.match_id == match_id,
            Prediction.points.is_not(None),
        )
        .group_by(User.id, User.name)
        .order_by(func.coalesce(func.sum(Prediction.points), 0).desc(), User.name.asc())
    )
    rows = (await session.execute(stmt)).all()

    entries: list[LeaderboardEntry] = []
    for idx, (uid, name, total_points) in enumerate(rows, start=1):
        entries.append(
            LeaderboardEntry(
                rank=idx,
                userId=uid,
                name=name,
                points=int(total_points),
            )
        )
    return LeaderboardResponse(matchId=match_id, leaderboard=entries)
