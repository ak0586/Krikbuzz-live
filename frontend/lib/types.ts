export interface ScoreSnapshot {
  runs: number;
  wickets: number;
  overs: string;
  runRate: number;
}

export interface OpenPredictionTarget {
  cycle: number;
  innings: number;
  over: number;
}

export interface MatchSummary {
  id: string;
  title: string;
  teamA: string;
  teamB: string;
  status: string;
}

export interface MatchDetail extends MatchSummary {
  cycle: number;
  innings: number;
  over: number;
  score: ScoreSnapshot;
  target: number | null;
  paused: boolean;
  striker: string | null;
  nonStriker: string | null;
  bowler: string | null;
  lastSeq: number;
  openPrediction: OpenPredictionTarget | null;
}

export interface BallItem {
  type: "ball";
  seq: number;
  matchId: string;
  cycle: number;
  innings: number;
  over: number;
  ball: number;
  batter: string;
  bowler: string;
  runs: number;
  extras: number;
  extraType: string | null;
  isLegal: boolean;
  wicket: string | null;
  score: ScoreSnapshot;
  commentary: string | null;
  ts: string;
}

export interface ChatItem {
  type: "chat";
  id: string;
  matchId: string;
  userId: string;
  name: string;
  text: string;
  ts: string;
}

export interface LeaderboardEntry {
  rank: number;
  userId: string;
  name: string;
  points: number;
}

export interface SummaryItem {
  type: "summary";
  matchId: string;
  cycle: number;
  innings: number;
  text: string;
  highlights: Array<Record<string, string | number>>;
}

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: string;
}

export interface AuthResponse {
  token: string;
  user: AuthUser;
}

export type PredictionBucket = "0-5" | "6-10" | "11+";

export type ConnectionState = "connecting" | "live" | "reconnecting" | "offline";

export interface BatterScoreRow {
  playerId: number;
  name: string;
  runs: number;
  balls: number;
  fours: number;
  sixes: number;
  strikeRate: number;
  isOut: boolean;
  dismissal: string;
}

export interface BowlerScoreRow {
  playerId: number;
  name: string;
  overs: string;
  runs: number;
  wickets: number;
  economy: number;
}

export interface ExtrasBreakdown {
  total: number;
  wides: number;
  noballs: number;
  byes: number;
  legbyes: number;
}

export interface InningsScorecard {
  innings: number;
  team: string;
  runs: number;
  wickets: number;
  overs: string;
  runRate: number;
  extras: ExtrasBreakdown;
  batting: BatterScoreRow[];
  bowling: BowlerScoreRow[];
}

export interface ScorecardResponse {
  matchId: string;
  cycle: number;
  innings: InningsScorecard[];
}
