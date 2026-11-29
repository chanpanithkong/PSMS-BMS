/**
 * Critical workflows (SRS §12, prompt §29) through the real UI: 1 loan disbursement, 2 partial repayment,
 * 3 renewal, 4 redemption and release, 5 cashier reconciliation. Requires the illustrative demo data.
 */
import { expect, test, type Page } from "@playwright/test";
import { loginAs, PNG, uniq } from "./helpers";

let ticket = "";
let contractUrl = "";

async function ensureSession(page: Page) {
  await page.goto("/cashier");
  const open = page.getByRole("button", { name: "Open session" });
  const close = page.getByRole("button", { name: "Close session" });
  await expect(open.or(close)).toBeVisible();
  if (await open.isVisible()) {
    const drawer = page.getByLabel("Drawer");
    await expect(drawer.locator("option:not([disabled])", { hasText: "USD" }).first()).toBeAttached();
    const options = await drawer.locator("option:not([disabled])").allTextContents();
    const usd = options.find((o) => o.includes("USD"));
    await drawer.selectOption({ label: usd! });
    await page.getByLabel("Opening float").fill("1000.00");
    await open.click();
    await expect(close).toBeVisible();
  }
}

test("1. loan disbursement: customer → item → appraisal → contract → approval → disbursement", async ({ browser }) => {
  const officer = await loginAs(browser, "demo.officer");
  const name = `E2E Customer ${uniq()}`;
  await officer.goto("/customers/new");
  await officer.getByLabel("Full name (Latin)").fill(name);
  await officer.getByLabel("Contact value").fill(`09${Date.now().toString().slice(-7)}`);
  await officer.getByRole("button", { name: "Add ID" }).click();
  await officer.getByLabel("Number").fill(`E2E${Date.now()}`);
  await officer.getByText("Verified (original sighted)").click();
  await officer.getByRole("button", { name: "Register customer" }).click();
  await expect(officer.getByRole("heading", { name })).toBeVisible();

  await officer.getByRole("link", { name: "Register item" }).click();
  await officer.getByLabel("Category").selectOption({ label: "Gold (illustrative)" });
  await officer.getByLabel("Description").fill("E2E gold bracelet");
  await officer.getByLabel("Karat").fill("22");
  await officer.getByLabel("Weight (g)").fill("10");
  await officer.getByLabel("Estimated market value").fill("900.00");
  await officer.getByLabel("Collateral (assessed) value").fill("800.00");
  await officer.getByLabel("Valuation basis").fill("10 g × reference price");
  await officer.getByLabel("Photos").setInputFiles({ name: "p.png", mimeType: "image/png", buffer: PNG });
  await officer.getByRole("button", { name: "Save item" }).click();
  await officer.waitForURL(/\/items\/[0-9a-f-]{36}$/);
  await expect(officer.getByText("Photographs (1)")).toBeVisible();

  await officer.goto("/contracts/new");
  await officer.getByLabel("Search customer").fill(name);
  await officer.getByRole("button", { name: new RegExp(name) }).click();
  await officer.getByRole("button", { name: "Next" }).click();
  await officer.getByRole("button", { name: /E2E gold bracelet/ }).click();
  await officer.getByRole("button", { name: "Next" }).click();
  await officer.getByLabel("Loan product (approved only)").selectOption({ index: 1 });
  await officer.getByLabel("Requested principal").fill("500.00");
  await officer.getByRole("button", { name: "Calculate preview" }).click();
  await expect(officer.getByText("Backend calculation preview")).toBeVisible();
  await expect(officer.getByText("Within approval limits")).toBeVisible();
  await officer.getByRole("button", { name: "Review" }).click();
  await officer.getByRole("button", { name: "Create and submit" }).click();
  await expect(officer.getByText("Approved", { exact: true }).first()).toBeVisible();
  contractUrl = officer.url();

  const cashier = await loginAs(browser, "demo.cashier");
  await ensureSession(cashier);
  await cashier.goto(contractUrl);
  await cashier.getByRole("button", { name: "Disburse" }).click();
  await expect(cashier.getByRole("dialog")).toContainText("500.00 USD");
  await cashier.getByRole("button", { name: "Disburse loan" }).click();
  await expect(cashier.getByRole("heading", { name: /^PC-/ })).toBeVisible();
  ticket = (await cashier.locator("p", { hasText: "ticket PT-" }).first().textContent())!.match(/PT-[\d-]+/)![0];

  const custodian = await loginAs(browser, "demo.custodian");
  await custodian.goto("/inventory/intake");
  const row = custodian.getByRole("row", { name: /E2E gold bracelet/ });
  await row.getByLabel("Location").selectOption({ index: 1 });
  await row.getByRole("button", { name: "Confirm intake" }).click();
  await expect(custodian.getByText("received into custody")).toBeVisible();
});

test("2. partial repayment: search → quote → allocation → post → receipt → balance", async ({ browser }) => {
  const cashier = await loginAs(browser, "demo.cashier");
  await cashier.goto("/payments/take");
  await cashier.getByLabel("Ticket or contract number").fill(ticket);
  await cashier.getByLabel("Ticket or contract number").press("Enter");
  await expect(cashier.getByText("Total payoff")).toBeVisible();
  await cashier.getByLabel("Amount received").fill("100.00");
  await cashier.getByRole("button", { name: "Review payment" }).click();
  await cashier.getByRole("button", { name: "Confirm and post" }).click();
  await expect(cashier.getByText(/Receipt RC-/)).toBeVisible();
  await expect(cashier.getByText("Principal remaining")).toBeVisible();
});

test("3. renewal: quote → required charges → new maturity → ticket with renewal suffix", async ({ browser }) => {
  const cashier = await loginAs(browser, "demo.cashier");
  await ensureSession(cashier);
  await cashier.goto("/renewals");
  await cashier.getByLabel("Ticket or contract number").fill(ticket);
  await cashier.getByLabel("Ticket or contract number").press("Enter");
  await expect(cashier.getByText("Renewal quote")).toBeVisible();
  await expect(cashier.getByText("All eligibility rules are met")).toBeVisible();
  await cashier.getByRole("button", { name: "Review renewal" }).click();
  await expect(cashier.getByRole("dialog")).toContainText("New maturity");
  await cashier.getByRole("button", { name: "Confirm and post" }).click();
  await expect(cashier.getByRole("heading", { name: "Renewal posted" })).toBeVisible();
  const renewed = (await cashier.locator("b", { hasText: /PT-/ }).first().textContent())!.match(/PT-[\w-]+/)![0];
  expect(renewed).not.toBe(ticket);
  expect(renewed.startsWith(ticket)).toBe(true);                 // same ticket number with a renewal suffix
  ticket = renewed;
});

test("4. redemption: payoff → payment → release by a different user → receipt", async ({ browser }) => {
  const cashier = await loginAs(browser, "demo.cashier");
  await cashier.goto("/redemption");
  await cashier.getByLabel("Ticket or contract number").fill(ticket);
  await cashier.getByLabel("Ticket or contract number").press("Enter");
  await cashier.getByRole("button", { name: "Review redemption" }).click();
  await cashier.getByRole("button", { name: "Confirm and post" }).click();
  await expect(cashier.getByText("Redemption paid")).toBeVisible();

  const custodian = await loginAs(browser, "demo.custodian");
  await custodian.goto("/redemption/release");
  await custodian.getByLabel("Ticket or contract number").fill(ticket);
  await custodian.getByLabel("Ticket or contract number").press("Enter");
  await expect(custodian.getByText("Ready for release.")).toBeVisible();
  await custodian.getByPlaceholder("Scan ticket").fill(ticket);
  await custodian.getByLabel("ID number").fill("E2E-ID-1234");
  await custodian.getByText("Identity checked against original ID").click();
  await custodian.getByRole("button", { name: "Review release" }).click();
  await custodian.getByRole("button", { name: "Release items" }).click();
  await expect(custodian.getByText(/Release RL-/)).toBeVisible();
});

test("5. cashier reconciliation: count → close (within tolerance)", async ({ browser }) => {
  const cashier = await loginAs(browser, "demo.cashier");
  await ensureSession(cashier);
  const expected = (await cashier.locator("dt", { hasText: "Expected balance" }).locator("xpath=following-sibling::dd").textContent())!.replace(/[^\d.]/g, "");
  await cashier.getByRole("button", { name: "Close session" }).click();
  await cashier.getByRole("dialog").locator('input[inputmode="decimal"]').fill(expected);
  await cashier.getByRole("button", { name: "Close and reconcile" }).click();
  await expect(cashier.getByText("Session closed")).toBeVisible();
});
