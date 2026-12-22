import uuid
from typing import Literal

from pydantic import BaseModel, Field

BucketLiteral = Literal["0-5", "6-10", "11+"]


class PredictionRequest(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=1, le=20)
    bucket: BucketLiteral


class PredictionResponse(BaseModel):
    id: uuid.UUID
    matchId: str
    cycle: int
    innings: int
    over: int
    bucket: str
    points: int | None


class LeaderboardEntry(BaseModel):
    rank: int
    userId: uuid.UUID
    name: str
    points: int


class LeaderboardResponse(BaseModel):
    matchId: str
    leaderboard: list[LeaderboardEntry]
