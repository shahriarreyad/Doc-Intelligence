import { expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_EMAIL;
const PASSWORD = process.env.E2E_PASSWORD;
const OUT = process.env.SCREEN_DIR;
test.skip(!EMAIL || !PASSWORD || !OUT, "visual check: set E2E_EMAIL, E2E_PASSWORD and SCREEN_DIR");

test("capture main pages", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL!);
  await page.getByLabel("Password").fill(PASSWORD!);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${OUT}/dashboard.png`, fullPage: true });
  await page.goto("/documents");
  await page.waitForTimeout(1000);
  await page.screenshot({ path: `${OUT}/library.png` });
  const first = page.locator("table a[href^='/documents/']", { hasText: ".pdf" }).first();
  await first.click();
  await page.getByLabel(/^total$/i).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/inspector.png` });
  await page.goto("/review");
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${OUT}/review.png` });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/documents");
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/mobile-library.png` });
});
