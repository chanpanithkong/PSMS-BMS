import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against a running PSMS stack loaded with the ILLUSTRATIVE demo data (python -m app.seed_demo).
 *   PSMS_URL=http://127.0.0.1:3100  PSMS_USERS_FILE=path/to/seed_demo_output.txt  npx playwright test
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: { baseURL: process.env.PSMS_URL || "http://127.0.0.1:3100", trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
});
