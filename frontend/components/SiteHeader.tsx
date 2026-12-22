"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";

export function SiteHeader() {
  const { user, ready, logout } = useAuth();

  return (
    <header className="sticky top-0 z-20 border-b border-emerald-950/10 bg-[#0d3b2e] text-white">
      <div className="mx-auto flex h-14 max-w-3xl items-center justify-between px-4">
        <Link
          href="/"
          className="flex items-center gap-2 text-base font-bold tracking-tight text-white hover:opacity-90"
        >
          <span
            aria-hidden="true"
            className="inline-block h-2.5 w-2.5 rounded-full bg-emerald-400"
          />
          Krikbuzz Live
        </Link>

        <nav aria-label="Account" className="flex items-center gap-3 text-sm">
          {!ready ? (
            <span className="h-4 w-16 rounded bg-white/15" aria-hidden="true" />
          ) : user ? (
            <>
              <span className="hidden text-emerald-100 sm:inline">{user.name}</span>
              <button
                type="button"
                onClick={logout}
                className="rounded-md border border-white/25 px-3 py-1 font-medium text-white transition hover:bg-white/10"
              >
                Sign out
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="font-medium text-emerald-100 transition hover:text-white"
              >
                Log in
              </Link>
              <Link
                href="/signup"
                className="rounded-md bg-emerald-400 px-3 py-1 font-semibold text-emerald-950 transition hover:bg-emerald-300"
              >
                Sign up
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
