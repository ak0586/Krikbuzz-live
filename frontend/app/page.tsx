import Link from "next/link";
import type { MatchSummary } from "@/lib/types";

export const dynamic = "force-dynamic";

async function loadMatches(): Promise<{ matches: MatchSummary[]; error: boolean }> {
  const base = process.env.INTERNAL_API_BASE_URL ?? "http://api1:8000";
  try {
    const res = await fetch(`${base}/api/matches`, { cache: "no-store" });
    if (!res.ok) return { matches: [], error: true };
    const data = (await res.json()) as { matches: MatchSummary[] };
    return { matches: data.matches, error: false };
  } catch {
    return { matches: [], error: true };
  }
}

export default async function HomePage() {
  const { matches, error } = await loadMatches();

  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <header className="mb-6">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
          Live Matches
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Follow ball-by-ball updates, predict the next over, and ask grounded match questions.
        </p>
      </header>

      {error ? (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-6 text-sm text-rose-800"
        >
          Unable to reach the match API right now. Please refresh in a moment.
        </div>
      ) : matches.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-4 py-10 text-center text-sm text-slate-600">
          No matches are live right now.
        </div>
      ) : (
        <ul className="space-y-3">
          {matches.map((match) => (
            <li key={match.id}>
              <Link
                href={`/match/${match.id}`}
                className="group block rounded-xl border border-slate-200 bg-white p-5 transition duration-150 hover:border-emerald-700/50 hover:shadow-sm active:scale-[0.985] active:border-emerald-700/60 active:bg-emerald-50/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide text-emerald-800">
                    <span
                      className="h-1.5 w-1.5 rounded-full bg-emerald-500"
                      aria-hidden="true"
                    />
                    {match.status}
                  </span>
                  <span className="text-xs font-medium text-emerald-800 transition-transform duration-150 group-hover:translate-x-0.5">
                    Open match →
                  </span>
                </div>
                <h2 className="mt-3 text-lg font-bold text-slate-900">{match.title}</h2>
                <p className="mt-1 text-sm text-slate-600">
                  {match.teamA} vs {match.teamB}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
