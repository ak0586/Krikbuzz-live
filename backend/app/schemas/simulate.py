from typing import Any, Literal

from pydantic import BaseModel


class SimulateRequest(BaseModel):
    action: Literal["start", "pause", "step"] = "step"


class SimulateResponse(BaseModel):
    matchId: str
    action: str
    paused: bool
    message: str
    ball: dict[str, Any] | None = None
