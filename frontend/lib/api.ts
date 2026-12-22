import type {
  AuthResponse,
  BallItem,
  ChatItem,
  LeaderboardEntry,
  PredictionBucket,
  ScorecardResponse,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(path, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (typeof body.detail === "string" && body.detail.trim()) {
        detail = body.detail;
      }
    } catch {
      // ignore parse errors
    }
    throw new ApiError(res.status, detail);
  }

  return (await res.json()) as T;
}

export async function login(email: string, password: string): Promise<AuthResponse> {
  return requestJson<AuthResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function signup(
  email: string,
  password: string,
  name: string,
): Promise<AuthResponse> {
  return requestJson<AuthResponse>("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify({ email, password, name }),
  });
}

export async function fetchBallsSince(matchId: string, since: number): Promise<BallItem[]> {
  const data = await requestJson<{ balls: BallItem[] }>(
    `/api/matches/${encodeURIComponent(matchId)}/balls?since=${Math.max(0, since)}`,
  );
  return data.balls;
}

export async function fetchLeaderboard(matchId: string): Promise<LeaderboardEntry[]> {
  const data = await requestJson<{ leaderboard: LeaderboardEntry[] }>(
    `/api/matches/${encodeURIComponent(matchId)}/leaderboard`,
  );
  return data.leaderboard;
}

export async function fetchRecentChat(matchId: string): Promise<ChatItem[]> {
  const data = await requestJson<{ messages: ChatItem[] }>(
    `/api/matches/${encodeURIComponent(matchId)}/chat`,
  );
  return data.messages;
}

export async function submitPrediction(
  matchId: string,
  token: string,
  innings: number,
  over: number,
  bucket: PredictionBucket,
): Promise<{ id: string; cycle: number; innings: number; over: number; bucket: string }> {
  return requestJson(`/api/matches/${encodeURIComponent(matchId)}/predictions`, {
    method: "POST",
    body: JSON.stringify({ innings, over, bucket }),
  }, token);
}

export async function postChatMessage(
  matchId: string,
  token: string,
  text: string,
): Promise<ChatItem> {
  return requestJson<ChatItem>(`/api/matches/${encodeURIComponent(matchId)}/chat`, {
    method: "POST",
    body: JSON.stringify({ text }),
  }, token);
}

export async function askMatch(
  matchId: string,
  token: string,
  question: string,
): Promise<{ answer: string; intent: string }> {
  return requestJson(`/api/matches/${encodeURIComponent(matchId)}/ask`, {
    method: "POST",
    body: JSON.stringify({ question }),
  }, token);
}

export async function fetchScorecard(matchId: string): Promise<ScorecardResponse> {
  return requestJson<ScorecardResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/scorecard`,
  );
}
