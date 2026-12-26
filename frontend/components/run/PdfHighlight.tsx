"use client";

import { useEffect, useRef } from "react";
import type { FieldOut } from "@/lib/types";
import { Button } from "../ui";

export type Source = { documentId: string; filename: string; field: FieldOut };

/** The page a value came from, with the quoted words highlighted. */
export function PdfHighlight({ source, onClose }: { source: Source | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (source) dialog.current?.showModal();
  }, [source]);
  if (!source) return null;
  const { field } = source;
  return (
    <dialog ref={dialog} onClose={onClose} className="m-auto w-full max-w-3xl rounded-lg p-4 backdrop:bg-black/50">
      <div className="mb-2 flex items-start justify-between gap-4">
        <p className="text-sm">
          <strong>{source.filename}</strong>, page {field.page}: “{field.quote}”
        </p>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Close
        </Button>
      </div>
      <div className="relative">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={`/api/v1/documents/${source.documentId}/pages/${field.page}`} alt={`Page ${field.page}`}
          className="w-full border" />
        {field.boxes.map(([x0, y0, x1, y1], i) => (
          <span key={i} aria-hidden className="absolute bg-yellow-300/40 ring-2 ring-yellow-500"
            style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` }} />
        ))}
      </div>
    </dialog>
  );
}

/** A value that opens its source when the document has one. */
export function Value({
  doc,
  field,
  onShow,
  children,
}: {
  doc: { id: string; filename: string };
  field?: FieldOut;
  onShow: (source: Source) => void;
  children?: React.ReactNode;
}) {
  const content = children ?? field?.raw_text ?? "not stated";
  if (!field?.page || !field.quote) return <span>{content}</span>;
  return (
    <button type="button" className="text-left underline decoration-dotted underline-offset-4"
      title="Show where this is in the document"
      onClick={() => onShow({ documentId: doc.id, filename: doc.filename, field })}>
      {content}
    </button>
  );
}
