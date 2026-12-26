"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "@/lib/api";
import type { User } from "@/lib/types";
import { Button, ErrorNote } from "./ui";

/** Requires a session, and hands the signed-in user to the page. */
export function Shell({ children }: { children: (user: User) => ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<User>("/auth/me").then(setUser, (e: ApiError) =>
      e.status === 401 ? router.replace("/login") : setError(e.message),
    );
  }, [router]);

  async function signOut() {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  }

  return (
    <>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between p-3">
          <Link href="/requests" className="font-semibold">
            ProcureMind
          </Link>
          {user && (
            <div className="flex items-center gap-3 text-sm">
              <span>
                {user.email} ({user.role})
              </span>
              <Button variant="outline" onClick={signOut}>
                Sign out
              </Button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-6xl space-y-4 p-4">
        <ErrorNote error={error} />
        {user ? children(user) : !error && <p>Loading…</p>}
      </main>
    </>
  );
}
