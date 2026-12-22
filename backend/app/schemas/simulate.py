from typing import Literal

from pydantic import BaseModel


class SimulateRequest(BaseModel):
    action: Literal["start", "pause", "step"] = "step"


class SimulateResponse(BaseModel):
    matchId: str
    action: str
    paused: bool
    message: str
