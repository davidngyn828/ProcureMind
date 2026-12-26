"use client";

import { useState } from "react";
import {
  ACTION_LABELS, actionsFor, describeCode, describePath, editActions, type Edit,
} from "@/lib/review";
import type { ReviewAction, ReviewItem, RunDocument } from "@/lib/types";
import { Button, Card, ErrorNote, control } from "../ui";
import { Value, type Source } from "./PdfHighlight";
import { ValueCheck } from "./ValueCheck";

type Draft = { type?: ReviewAction["type"]; value?: string; line?: string; reason?: string };

function toAction(doc: RunDocument, item: ReviewItem, draft: Draft): ReviewAction | null {
  const { type, value, line, reason } = draft;
  if (!type || !reason?.trim()) return null;
  const base = { type, document_id: doc.id, reason };
  if (type === "confirm") return { ...base, path: item.path! };
  if (type === "correct") return value?.trim() ? { ...base, path: item.path!, value } : null;
  if (type === "not_stated") return { ...base, path: item.path! };
  if (type === "acknowledge") return { ...base, code: item.code };
  if (type === "select_line") return line ? { ...base, line_index: Number(line) } : null;
  return base;
}

function configurations(doc: RunDocument) {
  const lines = new Map<number, string[]>();
  for (const field of doc.fields) {
    const match = field.path.match(/^line_items\[(\d+)\]\.(model|ram|storage|unit_price)$/);
    if (!match) continue;
    const index = Number(match[1]);
    lines.set(index, [...(lines.get(index) ?? []), field.raw_text ?? ""]);
  }
  return [...lines].sort(([a], [b]) => a - b);
}

export function ReviewPanel({
  documents,
  checkValues,
  onSubmit,
  onShow,
}: {
  documents: RunDocument[];
  checkValues: boolean;
  onSubmit: (actions: ReviewAction[]) => Promise<void>;
  onShow: (source: Source) => void;
}) {
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const flagged = documents.flatMap((doc) =>
    doc.review_items.map((item) => ({ doc, item, key: `${doc.id}:${item.code}:${item.path}` })),
  );
  const [edits, setEdits] = useState<Record<string, Record<string, Edit>>>({});
  const actions = [
    ...flagged.flatMap(({ doc, item, key }) => toAction(doc, item, drafts[key] ?? {}) ?? []),
    ...Object.entries(edits).flatMap(([id, changed]) => editActions(id, changed)),
  ];
  const accepting = checkValues && flagged.length === 0 && actions.length === 0;
  const set = (key: string, patch: Draft) => setDrafts({ ...drafts, [key]: { ...drafts[key], ...patch } });

  async function submit() {
    setBusy(true);
    setError(null);
    // Excluding a quote makes its other answers moot.
    const excluded = new Set(actions.filter((a) => a.type === "exclude").map((a) => a.document_id));
    const sent = actions.filter((a) => a.type === "exclude" || !excluded.has(a.document_id));
    const once = sent.filter(
      (a, i) => a.type !== "exclude" || sent.findIndex((b) => b.type === "exclude" && b.document_id === a.document_id) === i,
    );
    try {
      await onSubmit(once);
      setDrafts({});
      setEdits({});
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <Card title={checkValues && !flagged.length ? "Check the values" : `Needs your review (${flagged.length})`}>
      <ul className="space-y-4">
        {flagged.map(({ doc, item, key }) => {
          const field = doc.fields.find((f) => f.path === item.path);
          const draft = drafts[key] ?? {};
          return (
            <li key={key} data-testid="review-item" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm">
              <p className="font-medium">
                {doc.filename}: {describeCode(item.code)}
              </p>
              {item.path && (
                <p className="mt-1">
                  {describePath(item.path)}: <Value doc={doc} field={field} onShow={onShow} />
                </p>
              )}
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                <select aria-label="Action" className={control} value={draft.type ?? ""}
                  onChange={(e) => set(key, { type: e.target.value as ReviewAction["type"] })}>
                  <option value="">Choose what to do</option>
                  {actionsFor(item, field).map((type) => (
                    <option key={type} value={type}>{ACTION_LABELS[type]}</option>
                  ))}
                </select>
                {draft.type === "correct" && (
                  <input aria-label="Corrected value" className={control} placeholder="As it should read, e.g. $560.00"
                    value={draft.value ?? ""} onChange={(e) => set(key, { value: e.target.value })} />
                )}
                {draft.type === "select_line" && (
                  <select aria-label="Configuration" className={control} value={draft.line ?? ""}
                    onChange={(e) => set(key, { line: e.target.value })}>
                    <option value="">Choose configuration</option>
                    {configurations(doc).map(([index, parts]) => (
                      <option key={index} value={index}>{parts.join(", ")}</option>
                    ))}
                  </select>
                )}
                {draft.type && (
                  <input aria-label="Reason" className={control} placeholder="Reason (required)"
                    value={draft.reason ?? ""} onChange={(e) => set(key, { reason: e.target.value })} />
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {checkValues && (
        <ValueCheck documents={documents} edits={edits} onChange={setEdits} onShow={onShow} />
      )}
      <div className="mt-3 space-y-2">
        <ErrorNote error={error} />
        <Button onClick={submit} disabled={busy || (actions.length === 0 && !accepting)}>
          {accepting ? "Values look right, continue" : `Apply ${actions.length} decision(s)`}
        </Button>
      </div>
    </Card>
  );
}
