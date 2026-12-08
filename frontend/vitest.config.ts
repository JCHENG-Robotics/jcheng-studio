import { defineConfig } from "vitest/config";

// `e2e/` holds Playwright specs (`@playwright/test`), not vitest suites.
// Without this include, `vitest run` tries to execute them and fails to collect.
export default defineConfig({
  test: {
    include: ["src/**/*.test.{ts,tsx}"],
    // A zero-test run must fail: the frontend unit gate is a required check.
    passWithNoTests: false,
  },
});
