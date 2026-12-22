"use client";

import Link from "next/link";
import { useState } from "react";
import { ApiError, submitPrediction } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { OpenPredictionTarget, PredictionBucket } from "@/lib/types";

interface PredictTabProps {
  matchId: string;
  openPrediction: OpenPredictionTarget | null;
}

const BUCKETS: Array<{ value: PredictionBucket; label: string; hint: string }> = [
  { value: "0-5", label: "0–5 runs", hint: "Tight over" },
  { value: "6-10", label: "6–10 runs", hint: "Par over" },
  { value: "11+", label: "11+ runs", hint: "Big over" },
];

export function PredictTab({ matchId, openPrediction }: PredictTabProps) {
  const { token, user } = useAuth();
  const [selected, setSelected] = useState<PredictionBucket | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submittedKey, setSubmittedKey] = useState<string | null>(null);

  const windowKey = openPrediction
    ? `${openPrediction.cycle}-${openPrediction.innings}-${openPrediction.over}`
    : null;
  const alreadySubmitted = windowKey !== null && submittedKey === windowKey;

  async function handleSubmit() {
    if (!token || !openPrediction || !selected) return;
    setSubmitting(true);
    setError(null);
    try {
      await submitPrediction(
        matchId,
        token,
        openPrediction.innings,
        openPrediction.over,
        selected,
      );
      setSubmittedKey(windowKey);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Could not submit prediction. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-bold text-slate-900">Predict the next over</h2>
        {openPrediction && (
          <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 tabular-nums">
            Inn {openPrediction.innings} · Over {openPrediction.over}
          </span>
        )}
      </div>

      <p className="mt-1 text-sm text-slate-600">
        Exact bucket scores <strong>10 pts</strong>, adjacent bucket scores <strong>3 pts</strong>.
        Locks on the first delivery.
      </p>

      {!user ? (
        <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
          <Link href="/login" className="font-semibold text-emerald-800 underline">
            Log in
          </Link>{" "}
          or{" "}
          <Link href="/signup" className="font-semibold text-emerald-800 underline">
            sign up
          </Link>{" "}
          to submit over predictions and climb the leaderboard.
        </div>
      ) : !openPrediction ? (
        <p className="mt-4 text-sm text-slate-600">Waiting for next prediction window…</p>
      ) : alreadySubmitted ? (
        <div
          role="status"
          className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm font-medium text-emerald-900"
        >
          Prediction locked in for Innings {openPrediction.innings}, Over {openPrediction.over} (
          {selected}). Points will be awarded automatically when the over ends.
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <fieldset>
            <legend className="sr-only">Select runs bucket</legend>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              {BUCKETS.map((bucket) => {
                const active = selected === bucket.value;
                return (
                  <button
                    key={bucket.value}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setSelected(bucket.value)}
                    className={`rounded-lg border px-4 py-3 text-left transition ${
                      active
                        ? "border-emerald-700 bg-emerald-50 text-emerald-950 ring-1 ring-emerald-700"
                        : "border-slate-200 bg-white text-slate-800 hover:border-slate-300 hover:bg-slate-50"
                    }`}
                  >
                    <span className="block text-sm font-bold tabular-nums">{bucket.label}</span>
                    <span className="mt-0.5 block text-xs text-slate-500">{bucket.hint}</span>
                  </button>
                );
              })}
            </div>
          </fieldset>

          {error && (
            <p role="alert" className="text-sm font-medium text-rose-700">
              {error}
            </p>
          )}

          <button
            type="button"
            disabled={!selected || submitting}
            onClick={handleSubmit}
            className="w-full rounded-lg bg-[#0d3b2e] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[#135240] disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
          >
            {submitting ? "Submitting…" : "Lock prediction"}
          </button>
        </div>
      )}
    </div>
  );
}
