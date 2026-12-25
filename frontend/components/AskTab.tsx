"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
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

interface SpeechRecognitionResultLike extends ArrayLike<{ transcript: string }> {
  isFinal?: boolean;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: { results: ArrayLike<SpeechRecognitionResultLike> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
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
  const [listening, setListening] = useState(false);
  const [voiceSupported, setVoiceSupported] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<QaItem[]>([]);
  const askingRef = useRef(false);

  useEffect(() => {
    setVoiceSupported(getSpeechCtor() !== null);
  }, []);

  async function submitQuestion(q: string) {
    if (!token || !q.trim() || askingRef.current) return;
    askingRef.current = true;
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
      askingRef.current = false;
      setAsking(false);
    }
  }

  function handleVoiceAsk() {
    const Ctor = getSpeechCtor();
    if (!Ctor || listening || askingRef.current) return;
    setError(null);
    const recognition = new Ctor();
    recognition.lang = "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    let handled = false;
    setListening(true);

    recognition.onresult = (event) => {
      if (handled) return;
      const result = event.results[0];
      if (!result || result.isFinal === false) return;
      const transcript = result[0]?.transcript?.trim() ?? "";
      if (!transcript) return;
      handled = true;
      setListening(false);
      try {
        recognition.stop();
      } catch {
        // ignore if already stopped
      }
      setQuestion(transcript);
      void submitQuestion(transcript);
    };
    recognition.onerror = () => {
      setListening(false);
      setError("Could not hear question. Please type it below.");
    };
    recognition.onend = () => {
      setListening(false);
    };

    try {
      recognition.start();
    } catch {
      setListening(false);
      setError("Voice input unavailable. Please type your question.");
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
            {voiceSupported && (
              <button
                type="button"
                onClick={handleVoiceAsk}
                disabled={asking}
                aria-label={listening ? "Listening for question" : "Ask by voice"}
                className={`shrink-0 rounded-lg border px-3 py-2 text-sm font-semibold transition ${
                  listening
                    ? "border-rose-300 bg-rose-50 text-rose-800"
                    : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                {listening ? "Listening…" : "Voice"}
              </button>
            )}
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
            <ul
              tabIndex={0}
              aria-label="Question and answer history"
              className="max-h-[45vh] space-y-3 overflow-y-auto overscroll-contain border-t border-slate-100 pt-3 pr-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:rounded-lg"
            >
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
