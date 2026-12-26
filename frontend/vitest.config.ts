import { defineConfig } from "vitest/config";

// Browser tests under e2e/ belong to Playwright.
export default defineConfig({ test: { include: ["lib/**/*.test.ts"] } });
