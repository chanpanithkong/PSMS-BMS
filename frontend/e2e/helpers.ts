import { readFileSync } from "node:fs";
import { expect, type Browser, type Page } from "@playwright/test";

/** Demo credentials printed by `python -m app.seed_demo` (test values for this application only). */
export function demoPasswords(): Record<string, string> {
  const file = process.env.PSMS_USERS_FILE;
  if (!file) throw new Error("Set PSMS_USERS_FILE to the output of python -m app.seed_demo");
  const out: Record<string, string> = {};
  for (const line of readFileSync(file, "utf8").split(/\r?\n/).slice(1)) {
    const [u, p] = line.trim().split(/\s+/);
    if (u && p) out[u] = p;
  }
  return out;
}

export async function loginAs(browser: Browser, username: string): Promise<Page> {
  const pw = demoPasswords()[username];
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(pw);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => u.pathname === "/");
  await expect(page.getByText("Operational indicators")).toBeVisible();
  return page;
}

export const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");

export const uniq = () => Math.random().toString(36).slice(2, 7);
