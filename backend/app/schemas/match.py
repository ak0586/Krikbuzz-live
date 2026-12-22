from pydantic import BaseModel, ConfigDict


class MatchSummary(BaseModel):
    id: str
    title: str
    teamA: str
    teamB: str
    status: str

    model_config = ConfigDict(populate_by_name=True)


class MatchListResponse(BaseModel):
    matches: list[MatchSummary]


class ScoreSnapshot(BaseModel):
    runs: int
    wickets: int
    overs: str
    runRate: float


class OpenPredictionTarget(BaseModel):
    cycle: int
    innings: int
    over: int


class MatchDetailResponse(BaseModel):
    id: str
    title: str
    teamA: str
    teamB: str
    status: str
    cycle: int
    innings: int
    over: int
    score: ScoreSnapshot
    target: int | None
    paused: bool
    striker: str | None
    nonStriker: str | None
    bowler: str | None
    lastSeq: int
    openPrediction: OpenPredictionTarget | None
