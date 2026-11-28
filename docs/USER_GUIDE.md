# User guide (counter workflows)

Every screen shows only what your role may use; the server enforces the same rules. Financial actions always show a
confirmation with amount, breakdown and effect. Posted transactions are never edited — mistakes are corrected by an
approved reversal. Global search (Ctrl K) accepts ticket, contract, customer number, name, phone, item number or serial,
and works with barcode scanners.

## Loan officer
1. **Customers → Register customer**: name, one primary phone, identification (verified when the original is sighted).
   Duplicates by ID, name + date of birth or phone are flagged; an exact ID match needs a manager override.
2. **Pawn items → Register & appraise**: category attributes, condition, market and collateral value, valuation basis,
   intake photos (minimum per category). Collateral above market value goes to a manager for approval.
3. **Contracts → New contract**: customer → items → approved product and principal → **backend preview** (maturity,
   grace end, fees, net disbursement, payoff at maturity, LTV) → create and submit. Loans above the approved threshold,
   above the LTV limit or for restricted customers go to approval automatically.
4. **Collections**: log contacts, issue notices (PDF), request payment arrangements.

## Cashier
1. **Cashier → My session**: open with drawer, float and source (optionally counted by denomination).
2. **Disburse** an approved contract from its page (cash from your session or a referenced bank/wallet transfer).
3. **Repayments → Take repayment**: scan the ticket, review the quote, enter the amount and method; the allocation and
   remaining balance are shown on the receipt.
4. **Renewals**: eligibility checklist, renewal quote (optional principal reduction), post; the ticket gets an `-Rn` suffix.
5. **Redemption → Redemption payment**: pay exactly the payoff. You cannot release the items yourself.
6. **Close session**: count cash; differences above tolerance need a manager's approval with your explanation.

## Custodian
Intake tasks (location + seal/bag), movements, stock counts (scan, submit for manager sign-off), incidents, and
**Redemption → Item release** after verifying the ticket and identity.

## Manager / owner
**Approvals**: decide requests you did not raise (loans, reversals, refunds, waivers, cash differences, transfers,
renewal exceptions, valuation exceptions). Owners approve policy changes, products, exception releases, session
reopening, forfeiture and disposal. **Settings → Policies & thresholds** shows which policies are unconfigured or
pending approval. Managers resolve incidents and sign off stock counts.

## Forfeiture and disposal
Only when the forfeiture policy is approved: overdue contracts show their eligibility evidence; a manager opens a review
with a legal-check reference; the owner approves; forfeited items need an owner-approved disposal (method and minimum
price) before the sale is recorded with proceeds through a cashier session. Surplus/deficit is computed and flagged.

## Accountant / auditor
**Reports** (RPT-01…16, principal reconciliation FIN-07, operational income FIN-08) with Excel/PDF export, and the
**Audit log** (read-only; export for owner/auditor).
