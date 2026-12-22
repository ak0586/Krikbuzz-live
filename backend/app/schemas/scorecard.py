from pydantic import BaseModel


class BatterScoreRow(BaseModel):
    playerId: int
    name: str
    runs: int
    balls: int
    fours: int
    sixes: int
    strikeRate: float
    isOut: bool
    dismissal: str


class BowlerScoreRow(BaseModel):
    playerId: int
    name: str
    overs: str
    runs: int
    wickets: int
    economy: float


class ExtrasBreakdown(BaseModel):
    total: int
    wides: int
    noballs: int
    byes: int
    legbyes: int


class InningsScorecard(BaseModel):
    innings: int
    team: str
    runs: int
    wickets: int
    overs: str
    runRate: float
    extras: ExtrasBreakdown
    batting: list[BatterScoreRow]
    bowling: list[BowlerScoreRow]


class ScorecardResponse(BaseModel):
    matchId: str
    cycle: int
    innings: list[InningsScorecard]
