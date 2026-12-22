from pydantic import BaseModel


class BallScore(BaseModel):
    runs: int
    wickets: int
    overs: str
    runRate: float


class BallMessage(BaseModel):
    type: str = "ball"
    seq: int
    matchId: str
    cycle: int
    innings: int
    over: int
    ball: int
    batter: str
    bowler: str
    runs: int
    extras: int
    extraType: str | None
    isLegal: bool
    wicket: str | None
    score: BallScore
    commentary: str | None
    ts: str


class BallsListResponse(BaseModel):
    balls: list[BallMessage]
