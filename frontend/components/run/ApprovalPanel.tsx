"use client";

import { useState } from "react";
import { groupDigits } from "@/lib/format";
import type { QuoteResult } from "@/lib/types";
import { Button, Card, ErrorNote, control } from "../ui";

export function ApprovalPanel({
  results,
  onDecide,
}: {
  results: QuoteResult[];
  onDecide: (body: { decision: "approve" | "reject"; document_id?: string; reason: string }) => Promise<void>;
}) {
  const eligible = results.filter((r) => r.eligible);
  const [choice, setChoice] = useState(eligible[0]?.document_id);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try {
      await onDecide({ decision, reason, ...(decision === "approve" ? { document_id: choice } : {}) });
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Card title="Your decision">
      <div className="space-y-3 text-sm">
        {eligible.map((r) => (
          <label key={r.document_id} className="flex items-center gap-2">
            <input type="radio" name="quote" checked={choice === r.document_id} onChange={() => setChoice(r.document_id)} />
            {r.vendor_name}: {groupDigits(r.landed_total)} (rank {r.rank})
          </label>
        ))}
        <label className="block">
          <span className="mb-1 block font-medium">Reason (required)</span>
          <textarea className={control} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>
        <ErrorNote error={error} />
        <div className="flex gap-2">
          <Button disabled={busy || !reason.trim() || !choice} onClick={() => decide("approve")}>
            Approve
          </Button>
          <Button variant="danger" disabled={busy || !reason.trim()} onClick={() => decide("reject")}>
            Reject
          </Button>
        </div>
      </div>
    </Card>
  );
}
