"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApprovalPanel } from "@/components/run/ApprovalPanel";
import { ComparisonTable } from "@/components/run/ComparisonTable";
import { PdfHighlight, type Source } from "@/components/run/PdfHighlight";
import { Recommendation } from "@/components/run/Recommendation";
import { ReviewPanel } from "@/components/run/ReviewPanel";
import { Shell } from "@/components/Shell";
import { Badge, Card, ErrorNote } from "@/components/ui";
import { api } from "@/lib/api";
import type { RunOut, User } from "@/lib/types";

function Run({ user, id }: { user: User; id: string }) {
  const [run, setRun] = useState<RunOut | null>(null);
  const [source, setSource] = useState<Source | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () =>
      api<RunOut>(`/runs/${id}`).then(
        (next) => {
          setRun(next);
          setError(null);
        },
        (e: Error) => setError(e.message),
      ),
    [id],
  );
  useEffect(() => void load(), [load]);
  useEffect(() => {
    if (run?.status !== "processing") return;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [run?.status, load]);

  if (!run) return error ? <ErrorNote error={error} /> : <p>Loading…</p>;

  const post = async (path: string, body: object) =>
    setRun(await api<RunOut>(`/runs/${id}/${path}`, { method: "POST", body: JSON.stringify(body) }));
  const decided = run.approval;
  const approved = run.results.find((r) => r.document_id === decided?.document_id);

  return (
    <>
      <div className="flex items-center gap-2">
        <Link href={`/requests/${run.request_id}`} className="text-blue-700 hover:underline">
          Request
        </Link>
        <span>/ Comparison run</span>
        <span data-testid="run-status">
          <Badge status={run.status} />
        </span>
      </div>
      <ErrorNote error={error ?? run.error} />

      {run.status === "processing" && <Card><p>Reading and comparing the quotations…</p></Card>}

      {run.status === "needs_review" &&
        (user.role === "requester" ? (
          <ReviewPanel documents={run.documents} checkValues={run.check_values} onShow={setSource}
            onSubmit={(actions) => post("review", { actions })} />
        ) : (
          <Card><p>Waiting for the requester to review flagged values.</p></Card>
        ))}

      {run.results.length > 0 && (
        <ComparisonTable results={run.results} documents={run.documents} onShow={setSource} />
      )}
      {run.as_of && <Recommendation run={run} />}

      {run.status === "awaiting_approval" &&
        (user.role === "approver" ? (
          <ApprovalPanel results={run.results} onDecide={(body) => post("approval", body)} />
        ) : (
          <Card><p>Waiting for an approver. Sign in as an approver to decide.</p></Card>
        ))}

      {decided && (
        <Card title="Decision">
          <p className="text-sm">
            {decided.decision === "approve" ? `Approved ${approved?.vendor_name}` : "Rejected"} by{" "}
            {decided.approver_email}. Reason: {decided.reason}
          </p>
          <a href={`/api/v1/runs/${id}/report`} target="_blank" rel="noreferrer"
            className="text-sm text-blue-700 hover:underline">
            Open the decision report
          </a>
        </Card>
      )}
      <PdfHighlight source={source} onClose={() => setSource(null)} />
    </>
  );
}

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  return <Shell>{(user) => <Run user={user} id={id} />}</Shell>;
}
