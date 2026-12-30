import { expect, test } from "@playwright/test";

test("shows a real pending export and its approved result", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Run Desk" })).toBeVisible();
  await page.getByLabel("Report file").setInputFiles("reports/pending.json");
  await expect(page.getByRole("status")).toHaveText("Waiting for review");
  await expect(page.getByText("Execution trace is empty.")).toBeVisible();
  const original = await page.getByRole("region", { name: "Evidence identifiers" }).locator("code").first().textContent();

  await page.getByLabel("Report file").setInputFiles("reports/approved.json");
  await expect(page.getByRole("status")).toHaveText("Complete");
  await expect(page.getByText("Record operator decision")).toBeVisible();
  await expect(page.getByRole("row")).toHaveCount(32);
  await expect(page.getByRole("row", { name: "2025-01-03 0" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Evidence identifiers" }).locator("code").first()).toHaveText(original!);
});

test("rejects an invalid file without retaining previous data on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 380, height: 850 });
  await page.goto("/");
  await page.getByLabel("Report file").setInputFiles("reports/approved.json");
  await expect(page.getByRole("status")).toHaveText("Complete");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(380);
  await page.getByLabel("Report file").setInputFiles({
    name: "bad.json", mimeType: "application/json", buffer: Buffer.from('{"version": 9}'),
  });
  await expect(page.getByRole("alert")).toHaveText("Unsupported analytics report version.");
  await expect(page.getByRole("table")).toHaveCount(0);
});
