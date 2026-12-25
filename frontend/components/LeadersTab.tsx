"use client";

import { useEffect, useState } from "react";
import { fetchLeaderboard } from "@/lib/api";
import type { LeaderboardEntry } from "@/lib/types";

interface LeadersTabProps {
  matchId: string;
  liveLeaderboard: LeaderboardEntry[];
  onSeed: (entries: LeaderboardEntry[]) => void;
}

export default function LeadersTab({ matchId, liveLeaderboard, onSeed }: LeadersTabProps) {
  const [loading, setLoading] = useState(liveLeaderboard.length === 0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchLeaderboard(matchId)
      .then((entries) => {
        if (!active) return;
        onSeed(entries);
        setError(null);
      })
      .catch(() => {
        if (!active) return;
        setError("Could not load leaderboard.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [matchId, onSeed]);

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-500">
        Loading leaderboard…
      </div>
    );
  }

  if (error) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-6 text-center text-sm text-rose-800"
      >
        {error}
      </div>
    );
  }

  if (liveLeaderboard.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white px-4 py-10 text-center text-sm text-slate-600">
        No scored predictions yet. Predict the next over to appear on the board.
      </div>
    );
  }

  return (
    <div
      tabIndex={0}
      aria-label="Leaderboard"
      className="max-h-[60vh] overflow-y-auto overscroll-contain rounded-xl border border-slate-200 bg-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600"
    >
      <table className="w-full text-left text-sm">
        <thead className="sticky top-0 z-10 border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-600">
          <tr>
            <th scope="col" className="w-16 px-4 py-2.5">
              Rank
            </th>
            <th scope="col" className="px-4 py-2.5">
              Fan
            </th>
            <th scope="col" className="px-4 py-2.5 text-right">
              Points
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {liveLeaderboard.map((entry) => (
            <tr key={entry.userId}>
              <td className="px-4 py-2.5 font-semibold text-slate-700 tabular-nums">
                #{entry.rank}
              </td>
              <td className="px-4 py-2.5 font-medium text-slate-900">{entry.name}</td>
              <td className="px-4 py-2.5 text-right font-bold text-emerald-800 tabular-nums">
                {entry.points}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
