import { describePath, isClearable, type Edit } from "@/lib/review";
import type { RunDocument } from "@/lib/types";
import { Button, control } from "../ui";
import { Value, type Source } from "./PdfHighlight";

type Edits = Record<string, Record<string, Edit>>;

/** Every value that was read, so a wrong one can be changed even if nothing flagged it. */
export function ValueCheck({
  documents,
  edits,
  onChange,
  onShow,
}: {
  documents: RunDocument[];
  edits: Edits;
  onChange: (edits: Edits) => void;
  onShow: (source: Source) => void;
}) {
  const set = (id: string, path: string, edit: Edit | null) => {
    const changed = { ...edits[id] };
    if (edit) changed[path] = edit;
    else delete changed[path];
    onChange({ ...edits, [id]: changed });
  };

  return (
    <div className="mt-4 space-y-2">
      {documents.filter((d) => d.status === "extracted").map((doc) => (
        <details key={doc.id} className="rounded-md border border-slate-200 p-3 text-sm">
          <summary className="cursor-pointer font-medium">{doc.filename}</summary>
          <ul className="mt-2 space-y-2">
            {doc.fields.filter((f) => f.status !== "not_found").map((f) => {
              const edit = edits[doc.id]?.[f.path];
              const name = describePath(f.path);
              return (
                <li key={f.path} data-testid={`value-${f.path}`}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="w-52 shrink-0 text-slate-500">{name}</span>
                    <Value doc={doc} field={f} onShow={onShow} />
                    <Button variant="link" className="ml-auto" aria-label={`Change ${name}`}
                      onClick={() => set(doc.id, f.path, edit ? null : { value: "", reason: "", notStated: false })}>
                      {edit ? "Cancel" : "Change"}
                    </Button>
                  </div>
                  {edit && (
                    <div className="mt-1 grid gap-2 sm:grid-cols-3">
                      <input aria-label={`New ${name}`} className={control} disabled={edit.notStated}
                        placeholder="As it should read" value={edit.value}
                        onChange={(e) => set(doc.id, f.path, { ...edit, value: e.target.value })} />
                      <input aria-label={`Reason for ${name}`} className={control} placeholder="Reason (required)"
                        value={edit.reason} onChange={(e) => set(doc.id, f.path, { ...edit, reason: e.target.value })} />
                      {isClearable(f.path) && (
                        <label className="flex items-center gap-2">
                          <input type="checkbox" checked={edit.notStated}
                            onChange={(e) => set(doc.id, f.path, { ...edit, notStated: e.target.checked })} />
                          Not stated in the quote
                        </label>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </details>
      ))}
    </div>
  );
}
