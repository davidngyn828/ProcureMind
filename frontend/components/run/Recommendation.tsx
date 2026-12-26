import type { RunOut } from "@/lib/types";
import { Card } from "../ui";

export function Recommendation({ run }: { run: RunOut }) {
  const { explanation, results } = run;
  const vendor = (id: string) => results.find((r) => r.document_id === id)?.vendor_name;
  if (!results.some((r) => r.eligible))
    return (
      <Card title="Recommendation">
        <p className="text-sm">No quote meets the requirements, so there is nothing to approve.</p>
      </Card>
    );
  return (
    <Card title="Recommendation">
      {!explanation ? (
        <p className="text-sm">
          {results[0].vendor_name} ranks first. A written explanation could not be produced for this run.
        </p>
      ) : (
        <div className="space-y-3 text-sm">
          <p>{explanation.summary}</p>
          {(
            [["Strengths", explanation.strengths], ["Trade-offs", explanation.tradeoffs], ["Risks", explanation.risks]] as const
          ).map(([heading, reasons]) =>
            reasons.length === 0 ? null : (
              <div key={heading}>
                <h3 className="font-medium">{heading}</h3>
                <ul className="list-disc pl-5">
                  {reasons.map((r, i) => (
                    <li key={i}>
                      <span className="text-slate-500">{vendor(r.document_id)}: </span>
                      {r.text}
                    </li>
                  ))}
                </ul>
              </div>
            ),
          )}
        </div>
      )}
    </Card>
  );
}
