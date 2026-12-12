import path from "path";
import { expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_EMAIL;
const PASSWORD = process.env.E2E_PASSWORD;
const DATA = path.resolve(__dirname, "../../data/synthetic");
const PDF = path.join(DATA, "digital_pdf/syn-0020.pdf");
const XLSX = path.join(DATA, "xlsx/syn-0020.xlsx");

test.skip(!EMAIL || !PASSWORD, "Set E2E_EMAIL and E2E_PASSWORD (a reviewer or admin account) to run E2E tests");

test("upload → process → inspect → correct → compare", async ({ page }) => {
  // Login
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL!);
  await page.getByLabel("Password").fill(PASSWORD!);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  // Upload a PDF invoice and its spreadsheet export
  await page.goto("/upload");
  await page.getByTestId("file-input").setInputFiles([PDF, XLSX]);
  await expect(page.getByTestId("upload-row")).toHaveCount(2);
  await page.getByRole("button", { name: /upload 2 file/i }).click();

  // Wait until both are processed by the real pipeline
  const rows = page.getByTestId("upload-row");
  for (const name of ["syn-0020.pdf", "syn-0020.xlsx"]) {
    await expect(rows.filter({ hasText: name }).getByText(/^(Completed|Needs Review)$/)).toBeVisible({ timeout: 120_000 });
  }
  const pdfHref = await rows.filter({ hasText: "syn-0020.pdf" }).getByRole("link", { name: "Open" }).getAttribute("href");
  const xlsxHref = await rows.filter({ hasText: "syn-0020.xlsx" }).getByRole("link", { name: "Open" }).getAttribute("href");
  const pdfId = pdfHref!.split("/").pop()!;
  const xlsxId = xlsxHref!.split("/").pop()!;

  // Inspect the extraction
  await page.goto(pdfHref!);
  const form = page.getByRole("form", { name: "Extracted invoice fields" });
  await expect(form).toBeVisible();
  await expect(page.getByLabel(/^invoice number$/i)).not.toHaveValue("");
  await expect(page.getByLabel(/^total$/i)).not.toHaveValue("");

  // Human correction (audited, re-validated)
  const customer = page.getByLabel(/^customer$/i);
  const newName = `E2E Reviewed Customer ${Date.now()}`;
  await customer.fill(newName);
  await page.getByLabel(/reason/i).fill("E2E correction test");
  await page.getByRole("button", { name: /save corrections/i }).click();
  await expect(page.getByText("Corrections saved and re-validated")).toBeVisible();
  await expect(page.getByLabel(/^customer$/i)).toHaveValue(newName);

  // Manual cross-document comparison PDF ↔ Excel
  await page.goto("/verification");
  await page.getByLabel("Original document").selectOption(pdfId);
  await page.getByLabel("Comparison document").selectOption(xlsxId);
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Comparison report" })).toBeVisible();
  await expect(page.getByTestId("cmp-total")).toBeVisible();
  await expect(page.getByTestId("cmp-invoice_number").getByText("Match", { exact: true })).toBeVisible();
});
