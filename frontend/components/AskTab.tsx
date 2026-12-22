"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ApiError, askMatch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface AskTabProps {
  matchId: string;
}

interface QaItem {
  id: number;
  question: string;
  answer: string;
}

const SUGGESTIONS = [
  "What is the current score?",
  "Who is the top scorer?",
  "Who is the top wicket taker?",
  "How many boundaries so far?",
];

export default function AskTab({ matchId }: AskTabProps) {
  const { token, user } = useAuth();
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<QaItem[]>([]);

  async function submitQuestion(q: string) {
    if (!token || !q.trim() || asking) return;
    setAsking(true);
    setError(null);
    try {
      const res = await askMatch(matchId, token, q.trim());
      setHistory((prev) => [{ id: Date.now(), question: q.trim(), answer: res.answer }, ...prev]);
      setQuestion("");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Could not answer right now.");
      }
    } finally {
      setAsking(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submitQuestion(question);
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
      <h2 className="text-base font-bold text-slate-900">Ask the match</h2>
      <p className="mt-1 text-sm text-slate-600">
        Stats come strictly from stored ball records — never invented by the AI.
      </p>

      {!user ? (
        <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
          <Link href="/login" className="font-semibold text-emerald-800 underline">
            Log in
          </Link>{" "}
          to ask questions about the live match.
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap gap-2">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                disabled={asking}
                onClick={() => void submitQuestion(s)}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700 transition hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-900 disabled:opacity-50"
              >
                {s}
              </button>
            ))}
          </div>

          <form onSubmit={handleSubmit} className="flex gap-2">
            <label htmlFor="ask-input" className="sr-only">
              Ask a question about the match
            </label>
            <input
              id="ask-input"
              type="text"
              maxLength={240}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about score, run rate, top scorer…"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400"
            />
            <button
              type="submit"
              disabled={asking || question.trim().length < 2}
              className="shrink-0 rounded-lg bg-[#0d3b2e] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#135240] disabled:opacity-50"
            >
              {asking ? "…" : "Ask"}
            </button>
          </form>

          {error && (
            <p role="alert" className="text-sm font-medium text-rose-700">
              {error}
            </p>
          )}

          {history.length > 0 && (
            <ul className="space-y-3 border-t border-slate-100 pt-3">
              {history.map((item) => (
                <li key={item.id} className="rounded-lg bg-slate-50 p-3 text-sm">
                  <p className="font-semibold text-slate-900">{item.question}</p>
                  <p className="mt-1 text-slate-700">{item.answer}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
