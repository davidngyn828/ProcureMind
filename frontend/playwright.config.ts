import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  // Locally the installed Chrome is used; CI installs Playwright's Chromium.
  use: { baseURL: "http://localhost:3011", channel: process.env.CI ? undefined : "chrome" },
  webServer: [
    {
      command: "cd ../backend && uv run python -m tests.e2e_server",
      url: "http://127.0.0.1:8011/api/v1/health",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "pnpm exec next dev -p 3011",
      url: "http://localhost:3011/login",
      env: { API_URL: "http://127.0.0.1:8011" },
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
});
