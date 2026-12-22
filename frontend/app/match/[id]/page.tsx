import Link from "next/link";
import { MatchClient } from "@/components/MatchClient";
import type { BallItem, MatchDetail } from "@/lib/types";

export const dynamic = "force-dynamic";

async function loadMatchSnapshot(
  id: string,
): Promise<{ match: MatchDetail | null; balls: BallItem[] }> {
  const base = process.env.INTERNAL_API_BASE_URL ?? "http://api1:8000";
  try {
    const res = await fetch(`${base}/api/matches/${encodeURIComponent(id)}`, {
      cache: "no-store",
    });
    if (!res.ok) return { match: null, balls: [] };
    const match = (await res.json()) as MatchDetail;
    const since = Math.max(0, match.lastSeq - 20);
    const ballsRes = await fetch(
      `${base}/api/matches/${encodeURIComponent(id)}/balls?since=${since}`,
      { cache: "no-store" },
    );
    const ballsData = ballsRes.ok
      ? ((await ballsRes.json()) as { balls: BallItem[] })
      : { balls: [] };
    return { match, balls: ballsData.balls };
  } catch {
    return { match: null, balls: [] };
  }
}

export default async function MatchPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const { match, balls } = await loadMatchSnapshot(id);

  if (!match) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12">
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">
          <h1 className="text-xl font-bold text-slate-900">Match not found</h1>
          <p className="mt-2 text-sm text-slate-600">
            Could not load match &ldquo;{id}&rdquo;.
          </p>
          <Link
            href="/"
            className="mt-4 inline-block rounded-lg bg-[#0d3b2e] px-4 py-2 text-sm font-semibold text-white hover:bg-[#135240]"
          >
            Back to matches
          </Link>
        </div>
      </div>
    );
  }

  return <MatchClient initialMatch={match} initialBalls={balls} />;
}
