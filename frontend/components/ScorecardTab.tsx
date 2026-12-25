"use client";

import { useEffect, useState } from "react";
import { fetchScorecard } from "@/lib/api";
import type { ScorecardResponse } from "@/lib/types";

interface ScorecardTabProps {
  matchId: string;
  lastSeq: number;
}

export default function ScorecardTab({ matchId, lastSeq }: ScorecardTabProps) {
  const [data, setData] = useState<ScorecardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchScorecard(matchId)
      .then((card) => {
        if (!active) return;
        setData(card);
        setError(null);
      })
      .catch(() => {
        if (!active) return;
        setError("Could not load scorecard.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [matchId, lastSeq]);

  if (loading && !data) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-500">
        Loading scorecard…
      </div>
    );
  }

  if (error && !data) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-6 text-center text-sm text-rose-800"
      >
        {error}
      </div>
    );
  }

  if (!data || data.innings.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white px-4 py-10 text-center text-sm text-slate-600">
        No deliveries bowled yet in this cycle.
      </div>
    );
  }

  return (
    <div
      tabIndex={0}
      aria-label="Scorecard details"
      className="max-h-[60vh] space-y-4 overflow-y-auto overscroll-contain pr-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:rounded-xl"
    >
      {[...data.innings].reverse().map((inn) => (
        <section
          key={inn.innings}
          aria-label={`Innings ${inn.innings} scorecard`}
          className="overflow-hidden rounded-xl border border-slate-200 bg-white"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-3">
            <h2 className="text-sm font-bold text-slate-900">
              Innings {inn.innings} · {inn.team}
            </h2>
            <p className="text-sm font-bold text-emerald-900 tabular-nums">
              {inn.runs}/{inn.wickets}{" "}
              <span className="font-medium text-slate-600">
                ({inn.overs} ov, RR {inn.runRate.toFixed(2)})
              </span>
            </p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs sm:text-sm">
              <thead className="border-b border-slate-100 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-2">
                    Batter
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    R
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    B
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    4s
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    6s
                  </th>
                  <th scope="col" className="px-4 py-2 text-right">
                    SR
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {inn.batting.map((b) => (
                  <tr key={b.playerId}>
                    <td className="px-4 py-2">
                      <span className="block font-semibold text-slate-900">{b.name}</span>
                      <span
                        className={`block text-[11px] ${
                          b.isOut ? "text-slate-500" : "text-emerald-700"
                        }`}
                      >
                        {b.dismissal}
                      </span>
                    </td>
                    <td className="px-2 py-2 text-right font-bold text-slate-900 tabular-nums">
                      {b.runs}
                    </td>
                    <td className="px-2 py-2 text-right text-slate-600 tabular-nums">{b.balls}</td>
                    <td className="px-2 py-2 text-right text-slate-600 tabular-nums">{b.fours}</td>
                    <td className="px-2 py-2 text-right text-slate-600 tabular-nums">{b.sixes}</td>
                    <td className="px-4 py-2 text-right text-slate-600 tabular-nums">
                      {b.strikeRate.toFixed(1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="border-y border-slate-100 bg-slate-50/70 px-4 py-2 text-xs text-slate-600 tabular-nums">
            <span className="font-semibold text-slate-800">Extras:</span> {inn.extras.total} (wd{" "}
            {inn.extras.wides}, nb {inn.extras.noballs}, b {inn.extras.byes}, lb{" "}
            {inn.extras.legbyes})
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs sm:text-sm">
              <thead className="border-b border-slate-100 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-2">
                    Bowler
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    O
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    R
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    W
                  </th>
                  <th scope="col" className="px-4 py-2 text-right">
                    Econ
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {inn.bowling.map((bw) => (
                  <tr key={bw.playerId}>
                    <td className="px-4 py-2 font-medium text-slate-900">{bw.name}</td>
                    <td className="px-2 py-2 text-right text-slate-600 tabular-nums">{bw.overs}</td>
                    <td className="px-2 py-2 text-right text-slate-600 tabular-nums">{bw.runs}</td>
                    <td className="px-2 py-2 text-right font-bold text-slate-900 tabular-nums">
                      {bw.wickets}
                    </td>
                    <td className="px-4 py-2 text-right text-slate-600 tabular-nums">
                      {bw.economy.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </div>
  );
}
