import { expect, test } from "vitest";
import { groupDigits } from "./format";

test.each([
  ["285200.00", "285,200.00"],
  ["1234567.5", "1,234,567.5"],
  ["570.40", "570.40"],
  ["-1000", "-1,000"],
])("groups the digits of %s without rounding", (amount, shown) => {
  expect(groupDigits(amount)).toBe(shown);
});
