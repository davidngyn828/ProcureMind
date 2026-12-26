import type { FieldOut, ReviewAction, ReviewItem } from "./types";

type ActionType = ReviewAction["type"];

const BY_CODE: Record<string, ActionType[]> = {
  multiple_configurations: ["select_line"],
  quantity_differs: ["acknowledge"],
  totals_disagree: ["acknowledge", "correct"],
  tax_included: ["correct"],
  conditional_fee: ["correct"],
  unsupported_charge: ["correct"],
  extraction_failed: ["retry"],
};

/** What a reviewer can do about a flag. Excluding the quote is always possible. */
export function actionsFor(item: ReviewItem, field?: FieldOut): ActionType[] {
  const actions =
    BY_CODE[item.code] ??
    (field?.value != null ? (["confirm", "correct"] as const) : (["correct"] as const));
  const clearable = item.code === "needs_value" && item.path && isClearable(item.path);
  return [...actions, ...(clearable ? (["not_stated"] as const) : []), "exclude"];
}

// Mirrors the backend: values a comparison can do without.
const CLEARABLE =
  /^(quote_date|valid_until|prices_include_tax|tax|stated_total|delivery|payment_terms|line_items\[\d+\]\.(quantity|price_tiers\[\d+\]\.(min_qty|unit_price))|(fees|discounts)\[\d+\]\.(optional|condition))$/;

export const isClearable = (path: string) => CLEARABLE.test(path);

export type Edit = { value: string; reason: string; notStated: boolean };

/** Actions for values the requester chose to change although nothing flagged them. */
export function editActions(documentId: string, edits: Record<string, Edit>): ReviewAction[] {
  return Object.entries(edits).flatMap(([path, { value, reason, notStated }]): ReviewAction[] => {
    if (!reason.trim()) return [];
    const base = { document_id: documentId, path, reason };
    if (notStated) return [{ type: "not_stated", ...base }];
    return value.trim() ? [{ type: "correct", ...base, value }] : [];
  });
}

export const ACTION_LABELS: Record<ActionType, string> = {
  confirm: "Confirm value",
  correct: "Correct value",
  not_stated: "Not stated in the quote",
  acknowledge: "Accept as is",
  select_line: "Choose configuration",
  retry: "Try extraction again",
  exclude: "Exclude quote",
};

const CODE_TEXT: Record<string, string> = {
  needs_value: "A value is missing or could not be checked",
  multiple_configurations: "The quote offers several configurations",
  quantity_differs: "The offered quantity differs from the request. Accept only if the unit price and charges apply to your quantity",
  totals_disagree: "The quote's stated total does not match the computed total. The computed total will be used",
  tax_included: "Prices include tax. Enter the prices without tax",
  conditional_fee: "A fee depends on a condition. Enter the amount that applies",
  unsupported_charge: "A fee or discount is in a form that cannot be calculated. Enter the amount",
  extraction_failed: "The quote could not be read",
};

export const describeCode = (code: string) => CODE_TEXT[code] ?? code;

export function describePath(path: string | null): string {
  if (!path) return "";
  const names: Record<string, string> = { ram: "RAM", min_qty: "tier quantity" };
  return path
    .split(".")
    .map((part) => {
      const [, name, index] = part.match(/^(\w+?)(?:\[(\d+)\])?$/) ?? [part, part];
      const group: Record<string, string> = {
        line_items: "configuration", fees: "fee", discounts: "discount", price_tiers: "price tier",
      };
      if (index !== undefined) return `${group[name] ?? name} ${Number(index) + 1}`;
      return names[name] ?? name.replaceAll("_", " ");
    })
    .join(", ");
}
