"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { RequestForm } from "@/components/RequestForm";
import { Shell } from "@/components/Shell";
import { Badge, Button, Card, ErrorNote } from "@/components/ui";
import { api } from "@/lib/api";
import type { RequestOut, RunOut, User } from "@/lib/types";

const ACTIVE = ["processing", "needs_review", "awaiting_approval"];

function Detail({ user, id }: { user: User; id: string }) {
  const router = useRouter();
  const [request, setRequest] = useState<RequestOut | null>(null);
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const [checkValues, setCheckValues] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () => api<RequestOut>(`/requests/${id}`).then(setRequest, (e: Error) => setError(e.message)),
    [id],
  );
  useEffect(() => void load(), [load]);

  if (!request) return error ? <ErrorNote error={error} /> : <p>Loading…</p>;

  const editable =
    user.role === "requester" &&
    request.status !== "closed" &&
    !request.runs.some((r) => ACTIVE.includes(r.status));
  const chosen = request.documents.filter((d) => !skipped.has(d.id)).map((d) => d.id);

  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError((e as Error).message);
    }
    await load();
    setBusy(false);
  }

  const upload = (files: FileList) =>
    act(async () => {
      const problems: string[] = [];
      for (const file of Array.from(files)) {
        const body = new FormData();
        body.append("file", file);
        await api(`/requests/${id}/documents`, { method: "POST", body }).catch((e: Error) =>
          problems.push(`${file.name}: ${e.message}`),
        );
      }
      if (problems.length) throw new Error(problems.join(". "));
    });

  const start = () =>
    act(async () => {
      const run = await api<RunOut>(`/requests/${id}/runs`, {
        method: "POST",
        body: JSON.stringify({ document_ids: chosen, check_values: checkValues }),
      });
      router.push(`/runs/${run.id}`);
    });

  return (
    <>
      <div className="flex items-center gap-2">
        <h1 className="text-xl font-semibold">{request.title}</h1>
        <Badge status={request.status} />
      </div>
      <ErrorNote error={error} />

      <Card title="Requirements">
        {editing ? (
          <RequestForm
            initial={request}
            submitLabel="Save changes"
            onSubmit={async (body) => {
              await api(`/requests/${id}`, { method: "PATCH", body: JSON.stringify(body) });
              setEditing(false);
              await load();
            }}
          />
        ) : (
          <>
            <p className="text-sm">
              {request.quantity} units, at least {request.min_ram_gb} GB RAM and {request.min_storage_gb} GB
              storage, {request.min_warranty_months} months warranty, up to {request.budget_per_unit}{" "}
              {request.currency} per unit
              {request.max_delivery_days ? `, delivered within ${request.max_delivery_days} days` : ""}.
            </p>
            {editable && (
              <Button variant="link" onClick={() => setEditing(true)}>
                Edit requirements
              </Button>
            )}
          </>
        )}
      </Card>

      <Card title="Vendor quotations">
        {request.documents.length === 0 && <p className="text-sm">No quotations uploaded yet.</p>}
        <ul className="divide-y divide-slate-200">
          {request.documents.map((d) => (
            <li key={d.id} className="flex items-center gap-3 py-2 text-sm">
              {editable && (
                <input
                  type="checkbox"
                  aria-label={`Include ${d.filename}`}
                  checked={!skipped.has(d.id)}
                  onChange={(e) => {
                    const next = new Set(skipped);
                    if (e.target.checked) next.delete(d.id);
                    else next.add(d.id);
                    setSkipped(next);
                  }}
                />
              )}
              <a href={`/api/v1/documents/${d.id}/file`} target="_blank" rel="noreferrer"
                className="text-blue-700 hover:underline">
                {d.filename}
              </a>
              <span className="text-slate-500">{d.pages} page(s)</span>
              {editable && (
                <Button variant="link" className="ml-auto" disabled={busy}
                  onClick={() => act(() => api(`/documents/${d.id}`, { method: "DELETE" }))}>
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
        {editable && (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <label className="text-sm">
              <span className="mr-2 font-medium">Add PDF files</span>
              <input type="file" accept="application/pdf" multiple disabled={busy}
                onChange={(e) => {
                  if (e.target.files?.length) void upload(e.target.files);
                  e.target.value = "";
                }} />
            </label>
            <Button onClick={start} disabled={busy || chosen.length === 0}>
              Compare {chosen.length} quotation(s)
            </Button>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={checkValues} onChange={(e) => setCheckValues(e.target.checked)} />
              Let me check the values before ranking
            </label>
          </div>
        )}
      </Card>

      {request.runs.length > 0 && (
        <Card title="Runs">
          <ul className="space-y-1 text-sm">
            {request.runs.map((r) => (
              <li key={r.id} className="flex items-center gap-2">
                <Link href={`/runs/${r.id}`} className="text-blue-700 hover:underline">
                  {new Date(r.created_at).toLocaleString()}
                </Link>
                <Badge status={r.status} />
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

export default function RequestDetail() {
  const { id } = useParams<{ id: string }>();
  return <Shell>{(user) => <Detail user={user} id={id} />}</Shell>;
}
