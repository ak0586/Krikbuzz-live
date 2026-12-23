"use client";

import type { ConnectionState, MatchDetail, SummaryItem } from "@/lib/types";
import type { MatchLiveState } from "@/lib/useMatchSocket";
import { PushToggle } from "./PushToggle";

interface ScoreboardProps {
  match: MatchDetail;
  live: MatchLiveState;
}

const BADGE_STYLES: Record<ConnectionState, { label: string; dot: string; text: string }> = {
  live: { label: "Live", dot: "bg-emerald-400", text: "text-emerald-200" },
  connecting: { label: "Connecting…", dot: "bg-amber-300", text: "text-amber-100" },
  reconnecting: { label: "Reconnecting…", dot: "bg-amber-400", text: "text-amber-100" },
  offline: { label: "Offline (cached)", dot: "bg-rose-400", text: "text-rose-100" },
};

export function Scoreboard({ match, live }: ScoreboardProps) {
  const badge = BADGE_STYLES[live.connection];
  const battingTeam = live.innings === 1 ? match.teamA : match.teamB;
  const bowlingTeam = live.innings === 1 ? match.teamB : match.teamA;
  const summary: SummaryItem | null = live.summary;

  return (
    <section
      aria-label="Live scoreboard"
      className="overflow-hidden rounded-xl border border-emerald-950/10 bg-[#0d3b2e] text-white shadow-sm"
    >
      <div className="flex items-center justify-between gap-2 border-b border-white/10 px-4 py-2.5 text-xs">
        <span className="truncate font-medium text-emerald-100">
          {match.teamA} vs {match.teamB} · Cycle {live.cycle} · Inn {live.innings}
        </span>
        <div className="flex shrink-0 items-center gap-2">
          <PushToggle />
          <span
            className={`inline-flex shrink-0 items-center gap-1.5 font-semibold ${badge.text}`}
            role="status"
            aria-live="polite"
          >
            <span className={`h-2 w-2 rounded-full ${badge.dot}`} aria-hidden="true" />
            {badge.label}
          </span>
        </div>
      </div>

      <div className="px-4 py-4">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <div>
            <p className="text-xs font-medium uppercase tracking-wider text-emerald-200/90">
              {battingTeam} batting
            </p>
            <div className="mt-1 flex items-baseline gap-2.5" aria-live="polite">
              <span className="text-4xl font-bold tracking-tight tabular-nums sm:text-5xl">
                {live.score.runs}/{live.score.wickets}
              </span>
              <span className="text-base font-medium text-emerald-100 tabular-nums">
                ({live.score.overs} ov)
              </span>
            </div>
          </div>

          <div className="text-left sm:text-right">
            <p className="text-xs uppercase tracking-wider text-emerald-200/80">Run rate</p>
            <p className="mt-0.5 text-2xl font-semibold tabular-nums text-white">
              {live.score.runRate.toFixed(2)}
            </p>
            {live.target !== null && (
              <p className="text-xs font-medium text-emerald-200 tabular-nums">
                Target {live.target}
              </p>
            )}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-2 border-t border-white/10 pt-3 text-sm sm:grid-cols-2">
          <div className="flex items-center justify-between sm:justify-start sm:gap-2">
            <span className="text-emerald-200/80">On strike:</span>
            <span className="font-semibold text-white">{live.striker ?? "—"}</span>
          </div>
          <div className="flex items-center justify-between sm:justify-end sm:gap-2">
            <span className="text-emerald-200/80">Bowler ({bowlingTeam}):</span>
            <span className="font-semibold text-white">{live.bowler ?? "—"}</span>
          </div>
        </div>
      </div>

      {summary && (
        <div className="border-t border-emerald-400/25 bg-emerald-950/60 px-4 py-3 text-sm text-emerald-50">
          <p className="text-xs font-semibold uppercase tracking-wider text-emerald-300">
            Innings {summary.innings} Summary
          </p>
          <p className="mt-1 leading-relaxed">{summary.text}</p>
        </div>
      )}
    </section>
  );
}
