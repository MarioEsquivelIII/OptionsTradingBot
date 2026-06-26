import { expect, test } from "@playwright/test";

// End-to-end smoke test of the core flow (spec §27). Requires the full stack up.
test("dashboard shows PAPER mode and core navigation", async ({ page }) => {
  await page.goto("/");
  // Mode banner is always visible and shows paper trading.
  await expect(page.getByText("PAPER TRADING")).toBeVisible();
  // Live execution must be reported as disabled.
  await expect(page.getByText(/NO \(disabled\)/)).toBeVisible();
  // Overview cards render.
  await expect(page.getByText("Overview")).toBeVisible();
});

test("submit an idea and receive a recommendation", async ({ page }) => {
  await page.goto("/ideas");
  await page.getByPlaceholder(/New product cycle/).fill("Strong demand catalyst");
  await page.getByRole("button", { name: "Analyse" }).click();
  // A recommendation card with an action badge should appear.
  await expect(page.getByText(/BUY_CALL|BUY_PUT|WATCH|NO_TRADE/)).toBeVisible({ timeout: 15000 });
});

test("readiness is locked for a fresh account", async ({ page }) => {
  await page.goto("/readiness");
  await expect(page.getByText(/LOCKED/)).toBeVisible();
});
