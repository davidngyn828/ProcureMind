import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const quotes = ["northwind", "contoso", "initech", "fabrikam"].map((name) =>
  path.join(import.meta.dirname, "../../data/synthetic/quotes", `${name}.pdf`),
);

async function signIn(page: Page, role: "requester" | "approver") {
  await page.goto("/login");
  await page.getByLabel("Email").fill(`${role}@example.com`);
  await page.getByLabel("Password").fill(`e2e-${role}`);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(`${role}@example.com (${role})`)).toBeVisible();
}

test("quotes to approval", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));

  await signIn(page, "requester");
  await page.getByRole("link", { name: "New request" }).click();
  await page.getByLabel("Title").fill("500 business laptops");
  await page.getByRole("button", { name: "Create request" }).click();
  await page.getByLabel("Add PDF files").setInputFiles(quotes);
  await page.getByRole("button", { name: "Compare 4 quotation(s)" }).click();

  await expect(page.getByTestId("review-item")).toHaveCount(1);
  await expect(page.getByTestId("review-item")).toContainText("initech.pdf");
  await page.getByLabel("Action").selectOption({ label: "Accept as is" });
  await page.getByLabel("Reason").fill("Vendor confirmed the unit price");
  await page.getByRole("button", { name: "Apply 1 decision(s)" }).click();

  await expect(page.getByTestId("run-status")).toHaveText("awaiting approval");
  const rows = page.locator("tbody tr").filter({ has: page.getByRole("button", { name: "Evidence" }) });
  await expect(rows).toContainText(["Northwind Systems", "Contoso Devices", "Initech Supply", "Fabrikam"]);
  await expect(page.getByText("Not eligible: over budget.")).toBeVisible();

  // Every value leads back to its place in the document.
  await rows.first().getByRole("button", { name: "$580.00" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Unit price: $580.00");
  await expect
    .poll(() => dialog.getByRole("img").evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
  await expect(dialog.locator("span[aria-hidden]")).toHaveCount(1);
  await page.screenshot({ path: "test-results/highlight.png" });
  await dialog.getByRole("button", { name: "Close" }).click();

  const runUrl = page.url();
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, "approver");
  await page.goto(runUrl);
  await page.getByLabel("Reason (required)").fill("Lowest landed total");
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Approved Northwind Systems by approver@example.com")).toBeVisible();
  await page.screenshot({ path: "test-results/approved.png", fullPage: true });

  const report = await page.request.get(`/api/v1/runs/${runUrl.split("/").pop()}/report`);
  expect(report.status()).toBe(200);
  expect(await report.text()).toContain("Northwind Systems");
  expect(problems).toEqual([]);
});

test("a value that passed verification can still be changed", async ({ page }) => {
  await signIn(page, "requester");
  await page.getByRole("link", { name: "New request" }).click();
  await page.getByLabel("Title").fill("Check the values");
  await page.getByRole("button", { name: "Create request" }).click();
  await page.getByLabel("Add PDF files").setInputFiles(quotes.slice(0, 2));
  await page.getByLabel("Let me check the values before ranking").check();
  await page.getByRole("button", { name: "Compare 2 quotation(s)" }).click();

  await expect(page.getByRole("button", { name: "Values look right, continue" })).toBeEnabled();
  await page.getByText("northwind.pdf", { exact: true }).click();
  await page.getByRole("button", { name: "Change payment terms" }).click();
  await page.getByLabel("New payment terms").fill("Net 60");
  await page.getByLabel("Reason for payment terms").fill("Agreed by phone");
  await page.getByRole("button", { name: "Apply 1 decision(s)" }).click();

  await expect(page.getByTestId("run-status")).toHaveText("awaiting approval");
  await expect(page.getByRole("button", { name: "Net 60" })).toBeVisible();
});
