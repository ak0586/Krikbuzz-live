"use client";

import { useEffect, useReducer, useRef } from "react";
import type {
  BallItem,
  ChatItem,
  ConnectionState,
  LeaderboardEntry,
  MatchDetail,
  OpenPredictionTarget,
  ScoreSnapshot,
  SummaryItem,
} from "./types";

const MAX_FEED_BALLS = 200;
const MAX_CHAT_MESSAGES = 100;

export interface MatchLiveState {
  connection: ConnectionState;
  lastSeq: number;
  cycle: number;
  innings: number;
  over: number;
  score: ScoreSnapshot;
  target: number | null;
  striker: string | null;
  nonStriker: string | null;
  bowler: string | null;
  openPrediction: OpenPredictionTarget | null;
  balls: BallItem[]; // newest first, capped at MAX_FEED_BALLS
  chat: ChatItem[];
  leaderboard: LeaderboardEntry[];
  summary: SummaryItem | null;
}

type Action =
  | { type: "connection"; value: ConnectionState }
  | { type: "seed_balls"; balls: BallItem[] }
  | { type: "ball"; ball: BallItem }
  | { type: "commentary"; ballSeq: number; commentary: string }
  | { type: "prediction_window"; openPrediction: OpenPredictionTarget }
  | { type: "leaderboard"; leaderboard: LeaderboardEntry[] }
  | { type: "seed_chat"; messages: ChatItem[] }
  | { type: "chat"; message: ChatItem }
  | { type: "summary"; summary: SummaryItem };

function mergeBalls(existing: BallItem[], incoming: BallItem[]): BallItem[] {
  const bySeq = new Map<number, BallItem>();
  for (const b of existing) bySeq.set(b.seq, b);
  for (const b of incoming) bySeq.set(b.seq, b);
  return Array.from(bySeq.values())
    .sort((a, b) => b.seq - a.seq)
    .slice(0, MAX_FEED_BALLS);
}

function reducer(state: MatchLiveState, action: Action): MatchLiveState {
  switch (action.type) {
    case "connection":
      return { ...state, connection: action.value };
    case "seed_balls": {
      if (action.balls.length === 0) return state;
      const merged = mergeBalls(state.balls, action.balls);
      const newest = merged[0];
      return {
        ...state,
        balls: merged,
        lastSeq: newest ? Math.max(state.lastSeq, newest.seq) : state.lastSeq,
      };
    }
    case "ball": {
      if (action.ball.seq <= state.lastSeq) return state;
      const merged = mergeBalls(state.balls, [action.ball]);
      return {
        ...state,
        lastSeq: action.ball.seq,
        cycle: action.ball.cycle,
        innings: action.ball.innings,
        over: action.ball.over,
        score: action.ball.score,
        striker: action.ball.batter,
        bowler: action.ball.bowler,
        balls: merged,
      };
    }
    case "commentary": {
      const idx = state.balls.findIndex((b) => b.seq === action.ballSeq);
      if (idx === -1) return state;
      const next = [...state.balls];
      const current = next[idx];
      if (!current) return state;
      next[idx] = { ...current, commentary: action.commentary };
      return { ...state, balls: next };
    }
    case "prediction_window":
      return { ...state, openPrediction: action.openPrediction };
    case "leaderboard":
      return { ...state, leaderboard: action.leaderboard };
    case "seed_chat":
      return { ...state, chat: action.messages.slice(-MAX_CHAT_MESSAGES) };
    case "chat": {
      if (state.chat.some((m) => m.id === action.message.id)) return state;
      return { ...state, chat: [...state.chat, action.message].slice(-MAX_CHAT_MESSAGES) };
    }
    case "summary":
      return { ...state, summary: action.summary };
    default:
      return state;
  }
}

function buildWsUrl(matchId: string, since: number): string {
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) {
    return `${configured}?matchId=${encodeURIComponent(matchId)}&since=${since}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`;
}

export function useMatchSocket(initial: MatchDetail, initialBalls: BallItem[]) {
  const [state, dispatch] = useReducer(reducer, undefined, () => ({
    connection: "connecting" as ConnectionState,
    lastSeq: initial.lastSeq,
    cycle: initial.cycle,
    innings: initial.innings,
    over: initial.over,
    score: initial.score,
    target: initial.target,
    striker: initial.striker,
    nonStriker: initial.nonStriker,
    bowler: initial.bowler,
    openPrediction: initial.openPrediction,
    balls: [...initialBalls].sort((a, b) => b.seq - a.seq).slice(0, MAX_FEED_BALLS),
    chat: [],
    leaderboard: [],
    summary: null,
  }));

  const lastSeqRef = useRef<number>(state.lastSeq);
  lastSeqRef.current = state.lastSeq;

  useEffect(() => {
    let active = true;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let attempt = 0;

    const clearTimer = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
    };

    const connect = () => {
      if (!active) return;
      if (!navigator.onLine) {
        dispatch({ type: "connection", value: "offline" });
        return;
      }

      clearTimer();
      dispatch({ type: "connection", value: attempt === 0 ? "connecting" : "reconnecting" });

      const url = buildWsUrl(initial.id, lastSeqRef.current);
      const socket = new WebSocket(url);
      ws = socket;

      socket.onopen = () => {
        if (!active || ws !== socket) return;
        attempt = 0;
        dispatch({ type: "connection", value: "live" });
      };

      socket.onmessage = (event: MessageEvent<string>) => {
        if (!active || ws !== socket) return;
        try {
          const msg = JSON.parse(event.data) as Record<string, unknown>;
          switch (msg.type) {
            case "ball":
              dispatch({ type: "ball", ball: msg as unknown as BallItem });
              break;
            case "commentary":
              if (typeof msg.ballSeq === "number" && typeof msg.commentary === "string") {
                dispatch({
                  type: "commentary",
                  ballSeq: msg.ballSeq,
                  commentary: msg.commentary,
                });
              }
              break;
            case "prediction_window":
              if (msg.openPrediction && typeof msg.openPrediction === "object") {
                dispatch({
                  type: "prediction_window",
                  openPrediction: msg.openPrediction as OpenPredictionTarget,
                });
              }
              break;
            case "leaderboard":
              if (Array.isArray(msg.leaderboard)) {
                dispatch({
                  type: "leaderboard",
                  leaderboard: msg.leaderboard as LeaderboardEntry[],
                });
              }
              break;
            case "chat":
              dispatch({ type: "chat", message: msg as unknown as ChatItem });
              break;
            case "summary":
              dispatch({ type: "summary", summary: msg as unknown as SummaryItem });
              break;
            default:
              break;
          }
        } catch {
          // ignore malformed messages
        }
      };

      socket.onclose = () => {
        if (!active || ws !== socket) return;
        if (!navigator.onLine) {
          dispatch({ type: "connection", value: "offline" });
          return;
        }
        dispatch({ type: "connection", value: "reconnecting" });
        const base = Math.min(8000, 500 * Math.pow(2, attempt));
        const jitter = Math.random() * 400;
        attempt += 1;
        reconnectTimer = window.setTimeout(connect, base + jitter);
      };

      socket.onerror = () => {
        socket.close();
      };
    };

    const handleOnline = () => {
      attempt = 0;
      connect();
    };

    const handleOffline = () => {
      clearTimer();
      ws?.close();
      dispatch({ type: "connection", value: "offline" });
    };

    const handleVisibility = () => {
      if (document.visibilityState === "visible" && (!ws || ws.readyState !== WebSocket.OPEN)) {
        attempt = 0;
        connect();
      }
    };

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    document.addEventListener("visibilitychange", handleVisibility);

    connect();

    return () => {
      active = false;
      clearTimer();
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      document.removeEventListener("visibilitychange", handleVisibility);
      ws?.close();
    };
  }, [initial.id]);

  return { state, dispatch };
}
