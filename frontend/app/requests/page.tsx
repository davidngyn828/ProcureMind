"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Shell } from "@/components/Shell";
import { Badge, Card, ErrorNote } from "@/components/ui";
import { api } from "@/lib/api";
import type { RequestOut, User } from "@/lib/types";

function List({ user }: { user: User }) {
  const [rows, setRows] = useState<RequestOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<RequestOut[]>("/requests").then(setRows, (e: Error) => setError(e.message));
  }, []);

  return (
    <Card title="Purchase requests">
      {user.role === "requester" && (
        <p className="mb-3">
          <Link href="/requests/new" className="text-blue-700 hover:underline">
            New request
          </Link>
        </p>
      )}
      <ErrorNote error={error} />
      {!rows && !error && <p>Loading…</p>}
      {rows?.length === 0 && <p className="text-sm">No requests yet.</p>}
      <ul className="divide-y divide-slate-200">
        {rows?.map((r) => (
          <li key={r.id} className="flex items-center justify-between py-2">
            <Link href={`/requests/${r.id}`} className="text-blue-700 hover:underline">
              {r.title}
            </Link>
            <span className="flex items-center gap-2 text-sm">
              {r.quantity} units
              <Badge status={r.runs[0]?.status ?? r.status} />
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export default function Requests() {
  return <Shell>{(user) => <List user={user} />}</Shell>;
}
