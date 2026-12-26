"use client";

import { Fragment, useState } from "react";
import { groupDigits } from "@/lib/format";
import { describePath } from "@/lib/review";
import type { QuoteResult, RunDocument } from "@/lib/types";
import { Button, Card, cn } from "../ui";
import { Value, type Source } from "./PdfHighlight";

const WORDS: Record<string, string> = {
  ram: "not enough RAM", storage: "not enough storage", warranty: "warranty too short",
  budget: "over budget", delivery: "delivery too slow or not stated", currency: "different currency",
  expired: "quote has expired", payment_terms: "payment terms",
};
const words = (codes: string[]) => codes.map((c) => WORDS[c] ?? c).join(", ");

export function ComparisonTable({
  results,
  documents,
  onShow,
}: {
  results: QuoteResult[];
  documents: RunDocument[];
  onShow: (source: Source) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card title="Comparison">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-500">
            <tr>
              {["Rank", "Vendor", "Unit price", "Landed total", "Per unit", "RAM", "Storage",
                "Warranty", "Delivery", "Payment", "Score", ""].map((h, i) => (
                <th key={i} className="p-2 font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {results.map((r) => {
              const doc = documents.find((d) => d.id === r.document_id)!;
              const line = `line_items[${doc.line_index ?? 0}]`;
              const cell = (path: string, fallback: React.ReactNode) => (
                <Value doc={doc} field={doc.fields.find((f) => f.path === path)} onShow={onShow}>
                  {fallback}
                </Value>
              );
              return (
                <Fragment key={r.document_id}>
                  <tr className={cn("border-t border-slate-200", !r.eligible && "text-slate-500")}>
                    <td className="p-2">{r.rank ?? "–"}</td>
                    <td className="p-2 font-medium">{cell("vendor_name", r.vendor_name)}</td>
                    <td className="p-2">{cell(r.price_path, doc.fields.find((f) => f.path === r.price_path)?.raw_text)}</td>
                    <td className="p-2 tabular-nums">{groupDigits(r.landed_total)}</td>
                    <td className="p-2 tabular-nums">{groupDigits(r.effective_unit_cost)}</td>
                    <td className="p-2">{cell(`${line}.ram`, `${r.ram_gb} GB`)}</td>
                    <td className="p-2">{cell(`${line}.storage`, `${r.storage_gb} GB`)}</td>
                    <td className="p-2">{cell(`${line}.warranty`, `${r.warranty_months} mo`)}</td>
                    <td className="p-2">{cell("delivery", r.delivery_days == null ? "not stated" : `${r.delivery_days} d`)}</td>
                    <td className="p-2">{cell("payment_terms", r.payment_days == null ? "not stated" : `net ${r.payment_days}`)}</td>
                    <td className="p-2 tabular-nums">{r.score ?? "–"}</td>
                    <td className="p-2">
                      <Button variant="link" onClick={() => setOpen(open === r.document_id ? null : r.document_id)}>
                        Evidence
                      </Button>
                    </td>
                  </tr>
                  {(r.failures.length > 0 || r.missing.length > 0 || r.notes.length > 0) && (
                    <tr>
                      <td />
                      <td colSpan={11} className="px-2 pb-2 text-xs text-slate-600">
                        {r.failures.length > 0 && <p className="text-red-700">Not eligible: {words(r.failures)}.</p>}
                        {r.missing.length > 0 && <p>Not stated: {words(r.missing)}.</p>}
                        {r.notes.map((n) => <p key={n}>{n}</p>)}
                      </td>
                    </tr>
                  )}
                  {open === r.document_id && (
                    <tr>
                      <td />
                      <td colSpan={11} className="p-2">
                        <dl className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
                          {doc.fields.filter((f) => f.status !== "not_found" || f.review).map((f) => (
                            <div key={f.path} className="flex gap-2 text-xs">
                              <dt className="w-44 shrink-0 text-slate-500">{describePath(f.path)}</dt>
                              <dd>
                                <Value doc={doc} field={f} onShow={onShow} />
                                {f.status !== "verified" && <em className="ml-1">({f.status})</em>}
                                {f.review && (
                                  <span className="block text-slate-500">
                                    {f.review.by}: {f.review.reason}
                                    {f.review.original && ` (was ${f.review.original})`}
                                  </span>
                                )}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {documents.filter((d) => d.status === "excluded").map((d) => (
        <p key={d.id} className="mt-2 text-sm text-slate-600">
          {d.filename} was excluded: {d.exclude_reason}
        </p>
      ))}
    </Card>
  );
}
