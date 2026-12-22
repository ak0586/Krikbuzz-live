"use client";

import dynamic from "next/dynamic";
import { useCallback, useState, type KeyboardEvent } from "react";
import type { BallItem, ChatItem, LeaderboardEntry, MatchDetail } from "@/lib/types";
import { useMatchSocket } from "@/lib/useMatchSocket";
import { FeedTab } from "./FeedTab";
import { PredictTab } from "./PredictTab";
import { Scoreboard } from "./Scoreboard";

const ScorecardTab = dynamic(() => import("./ScorecardTab"), {
  loading: () => (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-500">
      Loading scorecard…
    </div>
  ),
});

const LeadersTab = dynamic(() => import("./LeadersTab"), {
  loading: () => (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-500">
      Loading leaderboard…
    </div>
  ),
});

const ChatTab = dynamic(() => import("./ChatTab"), {
  loading: () => (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-500">
      Loading chat…
    </div>
  ),
});

const AskTab = dynamic(() => import("./AskTab"), {
  loading: () => (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-500">
      Loading Ask the match…
    </div>
  ),
});

type TabId = "feed" | "scorecard" | "predict" | "leaders" | "chat" | "ask";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "feed", label: "Feed" },
  { id: "scorecard", label: "Scorecard" },
  { id: "predict", label: "Predict" },
  { id: "leaders", label: "Leaders" },
  { id: "chat", label: "Chat" },
  { id: "ask", label: "Ask" },
];

interface MatchClientProps {
  initialMatch: MatchDetail;
  initialBalls: BallItem[];
}

export function MatchClient({ initialMatch, initialBalls }: MatchClientProps) {
  const { state, dispatch } = useMatchSocket(initialMatch, initialBalls);
  const [activeTab, setActiveTab] = useState<TabId>("feed");

  const handleSeedLeaderboard = useCallback(
    (entries: LeaderboardEntry[]) => {
      dispatch({ type: "leaderboard", leaderboard: entries });
    },
    [dispatch],
  );

  const handleSeedChat = useCallback(
    (messages: ChatItem[]) => {
      dispatch({ type: "seed_chat", messages });
    },
    [dispatch],
  );

  function handleTabKeyDown(e: KeyboardEvent<HTMLButtonElement>, idx: number) {
    let nextIdx: number | null = null;
    if (e.key === "ArrowRight") nextIdx = (idx + 1) % TABS.length;
    if (e.key === "ArrowLeft") nextIdx = (idx - 1 + TABS.length) % TABS.length;
    if (nextIdx !== null) {
      e.preventDefault();
      const target = TABS[nextIdx];
      if (target) {
        setActiveTab(target.id);
        document.getElementById(`tab-${target.id}`)?.focus();
      }
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4 px-4 py-4 pb-10">
      <Scoreboard match={initialMatch} live={state} />

      <div
        role="tablist"
        aria-label="Match centre sections"
        className="flex gap-1 overflow-x-auto rounded-lg border border-slate-200 bg-white p-1"
      >
        {TABS.map((tab, idx) => {
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              id={`tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`panel-${tab.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(e, idx)}
              className={`min-w-0 flex-1 whitespace-nowrap rounded-md px-1.5 py-2 text-xs font-semibold transition sm:px-3 sm:text-sm ${
                selected
                  ? "bg-[#0d3b2e] text-white"
                  : "text-slate-700 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <div id={`panel-${activeTab}`} role="tabpanel" aria-labelledby={`tab-${activeTab}`}>
        {activeTab === "feed" && <FeedTab balls={state.balls} />}
        {activeTab === "scorecard" && (
          <ScorecardTab matchId={initialMatch.id} lastSeq={state.lastSeq} />
        )}
        {activeTab === "predict" && (
          <PredictTab matchId={initialMatch.id} openPrediction={state.openPrediction} />
        )}
        {activeTab === "leaders" && (
          <LeadersTab
            matchId={initialMatch.id}
            liveLeaderboard={state.leaderboard}
            onSeed={handleSeedLeaderboard}
          />
        )}
        {activeTab === "chat" && (
          <ChatTab
            matchId={initialMatch.id}
            messages={state.chat}
            onSeed={handleSeedChat}
          />
        )}
        {activeTab === "ask" && <AskTab matchId={initialMatch.id} />}
      </div>
    </div>
  );
}
