"use client";

import type { BallItem } from "@/lib/types";

interface FeedTabProps {
  balls: BallItem[];
}

function outcomeBadge(ball: BallItem): { label: string; style: string } {
  if (ball.wicket) {
    return { label: "W", style: "bg-rose-600 text-white" };
  }
  if (ball.extraType === "wide") {
    return { label: "WD", style: "bg-amber-500 text-amber-950" };
  }
  if (ball.extraType === "noball") {
    return { label: "NB", style: "bg-amber-500 text-amber-950" };
  }
  if (ball.extraType === "bye") {
    return { label: `${ball.extras}B`, style: "bg-slate-200 text-slate-800" };
  }
  if (ball.extraType === "legbye") {
    return { label: `${ball.extras}LB`, style: "bg-slate-200 text-slate-800" };
  }
  if (ball.runs === 6) {
    return { label: "6", style: "bg-emerald-700 text-white" };
  }
  if (ball.runs === 4) {
    return { label: "4", style: "bg-teal-600 text-white" };
  }
  return {
    label: String(ball.runs),
    style: "bg-slate-100 text-slate-800 border border-slate-200",
  };
}

export function FeedTab({ balls }: FeedTabProps) {
  if (balls.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white px-4 py-10 text-center text-sm text-slate-600">
        Waiting for the next delivery…
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <ul
        aria-label="Ball-by-ball commentary"
        tabIndex={0}
        className="max-h-[60vh] divide-y divide-slate-100 overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-emerald-600"
      >
        {balls.map((ball) => {
          const badge = outcomeBadge(ball);
          return (
            <li key={ball.seq} className="flex items-start gap-3 px-4 py-3">
              <div className="flex w-12 shrink-0 flex-col items-center">
                <span className="text-xs font-semibold text-slate-500 tabular-nums">
                  {ball.over - 1}.{ball.ball}
                </span>
                <span
                  className={`mt-1 inline-flex h-7 min-w-7 items-center justify-center rounded-md px-1.5 text-xs font-bold tabular-nums ${badge.style}`}
                >
                  {badge.label}
                </span>
              </div>

              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-900">
                  <span>{ball.bowler}</span>
                  <span className="mx-1 text-slate-400">to</span>
                  <span>{ball.batter}</span>
                  <span className="ml-2 text-xs font-normal text-slate-500 tabular-nums">
                    ({ball.score.runs}/{ball.score.wickets})
                  </span>
                </p>
                <p className="mt-0.5 text-sm leading-snug text-slate-600">
                  {ball.commentary ?? "Commentary arriving…"}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
