/**
 * Workflow 6 (SRS §12): forfeiture review through the real UI — eligibility evidence, legal-check reference, owner
 * approval by a different user, contract and item forfeited, disposal request. Forfeiture needs a contract more than
 * 30 days past grace with a delivered final notice, so the contract is prepared beforehand with back-dated postings:
 *   APP_ENV=test python -m tests.e2e_setup --creds <seed_demo output> --out e2e-fixture.json   (backend)
 *   PSMS_E2E_FIXTURE=e2e-fixture.json npx playwright test e2e/forfeiture.spec.ts
 */
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { loginAs } from "./helpers";

const fixture = process.env.PSMS_E2E_FIXTURE ? JSON.parse(readFileSync(process.env.PSMS_E2E_FIXTURE, "utf8")) : null;

test("6. forfeiture: evidence → legal check → owner approval → forfeited → disposal request", async ({ browser }) => {
  test.skip(!fixture, "Set PSMS_E2E_FIXTURE (python -m tests.e2e_setup)");
  const number: string = fixture.forfeiture_contract_number;

  const manager = await loginAs(browser, "demo.manager");
  await manager.goto("/forfeiture");
  const row = manager.locator("div.rounded-lg.border", { hasText: number });
  await expect(row.getByText("Eligible for review")).toBeVisible();
  await row.getByRole("button", { name: "Evidence" }).click();
  const dialog = manager.getByRole("dialog");
  await expect(dialog).toContainText(`Eligibility evidence — ${number}`);
  await dialog.getByLabel("Legal-check confirmation reference").fill("E2E-LEGAL-1");
  await dialog.getByRole("button", { name: "Open forfeiture review" }).click();
  await expect(manager.getByText("Review opened and sent for owner approval")).toBeVisible();

  const owner = await loginAs(browser, "demo.owner");
  await owner.goto("/approvals");
  await owner.getByRole("row", { name: new RegExp(`Forfeit ${number}`) }).getByRole("link").first().click();
  await expect(owner.getByText(new RegExp(`Forfeit ${number}`)).first()).toBeVisible();
  await owner.getByRole("button", { name: "Approve" }).click();
  await expect(owner.getByRole("button", { name: "Approve" })).toBeHidden();        // decided: the decision panel closes

  await manager.goto(`/contracts/${fixture.forfeiture_contract_id}`);
  await expect(manager.getByText("Forfeited", { exact: true }).first()).toBeVisible();
  await manager.goto("/forfeiture/disposals");
  const item = manager.getByRole("row", { name: new RegExp(fixture.forfeiture_item) });
  await item.getByRole("button", { name: "Request disposal" }).click();
  const req = manager.getByRole("dialog");
  await req.locator("input").nth(0).fill("450.00");                      // minimum price
  await req.locator("input").nth(1).fill("E2E reference gold price");    // valuation basis
  await req.locator("textarea").fill("E2E auction of forfeited item");   // reason
  await req.getByRole("button", { name: "Send to owner" }).click();
  await expect(manager.getByText("Disposal request sent")).toBeVisible();
});
