"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, fetchRecentChat, postChatMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ChatItem } from "@/lib/types";

interface ChatTabProps {
  matchId: string;
  messages: ChatItem[];
  onSeed: (msgs: ChatItem[]) => void;
}

export default function ChatTab({ matchId, messages, onSeed }: ChatTabProps) {
  const { token, user } = useAuth();
  const [loading, setLoading] = useState(messages.length === 0);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchRecentChat(matchId)
      .then((msgs) => {
        if (!active) return;
        onSeed(msgs);
        setError(null);
      })
      .catch(() => {
        if (!active) return;
        setError("Could not load chat history.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [matchId, onSeed]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!token || !text.trim() || sending) return;
    setSending(true);
    setError(null);
    try {
      await postChatMessage(matchId, token, text.trim());
      setText("");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Failed to send message.");
      }
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div
        tabIndex={0}
        className="max-h-[55vh] min-h-48 overflow-y-auto overscroll-contain px-4 py-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-emerald-600"
      >
        {loading ? (
          <p className="py-8 text-center text-sm text-slate-500">Loading fan chat…</p>
        ) : messages.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-500">
            No messages yet. Say hello to the match thread.
          </p>
        ) : (
          <ul aria-label="Fan chat messages" className="space-y-3">
            {messages.map((m) => (
              <li key={m.id} className="text-sm">
                <span className="font-semibold text-emerald-900">{m.name}</span>
                <span className="ml-2 text-slate-800">{m.text}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="border-t border-slate-200 bg-slate-50 p-3">
        {!user ? (
          <p className="text-sm text-slate-700">
            <Link href="/login" className="font-semibold text-emerald-800 underline">
              Log in
            </Link>{" "}
            to join the live fan chat.
          </p>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-2">
            <div className="flex gap-2">
              <label htmlFor="chat-input" className="sr-only">
                Chat message
              </label>
              <input
                id="chat-input"
                type="text"
                maxLength={300}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Share a reaction (max 300 chars)"
                className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400"
              />
              <button
                type="submit"
                disabled={sending || !text.trim()}
                className="shrink-0 rounded-lg bg-[#0d3b2e] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#135240] disabled:opacity-50"
              >
                {sending ? "…" : "Send"}
              </button>
            </div>
            <div className="flex items-center justify-between text-xs">
              <span className="text-rose-700" role="alert">
                {error ?? ""}
              </span>
              <span className="text-slate-500 tabular-nums">{text.length}/300</span>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
