import { expect, test } from "vitest";
import { actionsFor, editActions } from "./review";
import type { FieldOut } from "./types";

const field = (value: string | null, status: string): FieldOut => ({
  path: "p", raw_text: value, quote: value, page: 1, value, status, boxes: [],
});

test.each([
  ["multiple_configurations", undefined, ["select_line", "exclude"]],
  ["quantity_differs", field("400", "verified"), ["acknowledge", "exclude"]],
  ["totals_disagree", field("1", "verified"), ["acknowledge", "correct", "exclude"]],
  ["tax_included", field("580", "verified"), ["correct", "exclude"]],
  ["conditional_fee", field("flat:100", "verified"), ["correct", "exclude"]],
  ["unsupported_charge", field(null, "unparseable"), ["correct", "exclude"]],
  ["extraction_failed", undefined, ["retry", "exclude"]],
])("%s follows the flag table", (code, value, expected) => {
  expect(actionsFor({ code, path: null }, value)).toEqual(expected);
});

test("a value can be confirmed only when there is one to confirm", () => {
  const item = { code: "needs_value", path: "p" };
  expect(actionsFor(item, field("580", "unverified"))).toEqual(["confirm", "correct", "exclude"]);
  expect(actionsFor(item, field(null, "not_found"))).toEqual(["correct", "exclude"]);
  expect(actionsFor(item, field(null, "unparseable"))).toEqual(["correct", "exclude"]);
  expect(actionsFor(item, undefined)).toEqual(["correct", "exclude"]);
});

test.each([
  ["payment_terms", true],
  ["fees[0].condition", true],
  ["line_items[0].quantity", true],
  ["line_items[0].price_tiers[1].unit_price", true],
  ["vendor_name", false],
  ["line_items[0].unit_price", false],
  ["fees[0].amount", false],
])("%s can be marked not stated: %s", (path, clearable) => {
  const actions = actionsFor({ code: "needs_value", path }, field(null, "unparseable"));
  expect(actions.includes("not_stated")).toBe(clearable);
});

const edit = (value: string, reason: string, notStated = false) => ({ value, reason, notStated });

test("edits to unflagged values become actions once they have a value and a reason", () => {
  expect(
    editActions("d1", {
      "line_items[0].unit_price": edit("$590.00", "misread tier"),
      "line_items[0].ram": edit("32 GB", " "),
      payment_terms: edit("", "not on the quote", true),
      delivery: edit("", "no value yet"),
    }),
  ).toEqual([
    { type: "correct", document_id: "d1", path: "line_items[0].unit_price", value: "$590.00", reason: "misread tier" },
    { type: "not_stated", document_id: "d1", path: "payment_terms", reason: "not on the quote" },
  ]);
});
