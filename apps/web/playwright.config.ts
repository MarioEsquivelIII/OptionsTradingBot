import { defineConfig, devices } from "@playwright/test";

// E2E tests assume the full stack is running (API on :8000, web on :3000).
// Start it with `make up`, then `npm run test:e2e`.
export default defineConfig({
  testDir: "./e2e",
  timeout: 30000,
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://localhost:3000",
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
