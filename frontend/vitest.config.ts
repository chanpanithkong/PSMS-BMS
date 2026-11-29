import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Component and unit tests (jsdom). End-to-end tests live in e2e/ and run with Playwright.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
  esbuild: { jsx: "automatic" },
  test: { environment: "jsdom", include: ["tests/**/*.test.{ts,tsx}"] },
});
