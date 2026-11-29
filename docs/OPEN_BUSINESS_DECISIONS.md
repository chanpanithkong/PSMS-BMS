# Open Business Decisions and Policy Register

Source: PSMS-SRS-001 v0.9 (draft, **not approved**). The SRS states that no rate, fee, method, allocation order,
forfeiture rule or legal procedure in it is confirmed (CN-07, CN-09). This register records how the software
handles every unresolved policy so that **nothing is silently invented**.

## How unresolved policy is handled in the software

| Mechanism | Behaviour |
|---|---|
| Policy settings (`settings` table, `classification = POLICY`) | Seeded with `status = UNCONFIGURED` and **no value**. Any workflow that needs an unconfigured policy is refused with `422 BUSINESS_RULE_VIOLATION` and `rule_id = POLICY_NOT_CONFIGURED`, naming the setting. |
| Activating a policy value | MANAGER/OWNER drafts the value → a `POLICY_CHANGE` approval request is created → a **different** user holding `policy.approve` (OWNER) approves → value becomes `ACTIVE` with a new version. Each version records `approval_request_id` and the free-text `legal_review_reference`. |
| Loan products | Every calculation parameter is mandatory on the product; **no field has a default**. Products are `DRAFT` until submitted and approved by a different OWNER (`POLICY_CHANGE`). Contracts copy the full product into an immutable `contract_terms` version. |
| Approval thresholds | Where a threshold is unconfigured, the conservative behaviour applies and is documented below (e.g. "every loan requires approval", "every non-zero cash difference requires approval"). This is a control default, not a business policy. |
| Development data | `python -m app.seed_demo` loads the **illustrative** SRS §4.5.6 values (3 %/month, etc.) into a development database only. Every record it creates is labelled `ILLUSTRATIVE — NOT APPROVED`. It refuses to run when `APP_ENV=production`. |

UI: every policy screen shows a status badge (`Unconfigured`, `Draft`, `Pending approval`, `Active`) and the text
"Pending business-owner approval" for any policy that has never been approved.

## Register

| ID | Decision (SRS ref) | Owner | Software status / current behaviour |
|---|---|---|---|
| OQ-02/03 | Country, applicable law, licensing, AML/KYC | Business owner, Legal adviser | **Unresolved.** No legal compliance is claimed. Products and forfeiture policy carry a free-text `legal_review_reference`. |
| OQ-04 | Interest methods, rates, rate units, day-count basis, minimum charge | Owner, Legal, Accountant | Engine implements M1–M4 (+M5 capitalisation flag) exactly as SRS §4.5.2. Which are enabled is a per-product choice; global `calc.enabled_methods` is UNCONFIGURED → no product can be submitted until set. Max rate per method is `calc.max_rates` (hard limit, BR-INT-001), UNCONFIGURED. |
| OQ-04 (M4) | Flat charge behaviour after maturity | Owner, Legal | **Not specified by SRS.** Product field `flat_post_maturity` is mandatory: `NONE` (single term charge) or `PER_STARTED_TERM`. No default. |
| OQ-04 (M2) | Monthly pro-rata divisor | Owner, Accountant | Product `day_count_basis` = `DIV_30` or `ACTUAL_MONTH`, mandatory. |
| OQ-04 (min charge) | Minimum charge applies to what period | Accountant | **Design interpretation:** minimum applies once per term version, measured from the term start date (a same-day redemption is charged `min_charge_days`; later settlements are not charged the minimum again). Needs accountant confirmation. |
| OQ-06 | Currencies, minor units, cash rounding, exchange | Accountant | `currency.catalogue` seeded with ISO-4217 minor units only (USD 2, KHR 0). Cash rounding unit per product (`cash_rounding_unit`, optional). One currency per contract (AS-03). No FX. |
| OQ-07 | Fees (types, amounts, legality) | Owner, Legal | Fee engine supports FIXED, PERCENT_PRINCIPAL, TIERED with min/max and triggers ORIGINATION, RENEWAL, LOST_TICKET, REPRINT. STORAGE_PERIOD trigger is **not implemented** (rejected by validation) pending a definition of the accrual period. No fee exists unless configured on an approved product. |
| OQ-08 | Term length, min/max principal, max LTV, renewals | Owner | Mandatory product fields; category `max_ltv` optional override. |
| OQ-09 | Grace period; interest/overdue during grace and after maturity | Owner, Legal | Product: `grace_days` (mandatory), `interest_accrual_end` (`NONE`/`MATURITY`/`GRACE_END`, mandatory), `overdue_rule` (`NONE`, `DAILY_PERCENT_PRINCIPAL`, `FIXED_PER_PERIOD`, optional cap). Overdue never accrues during grace (BR-OVD-001, fixed). |
| OQ-10 | Payment allocation order | Legal, Accountant | Product `allocation_order` mandatory (permutation of FEE, OVERDUE, INTEREST, PRINCIPAL). SRS default order is offered as a pre-fill labelled "SRS proposed default — not approved". |
| OQ-11 | Early redemption | Owner, Legal | Product `early_redemption_rule` mandatory (`INTEREST_TO_DATE`, `PRO_RATA_FLAT`, `FULL_TERM_FLAT`). |
| OQ-12 | Renewal: what must be paid, new term basis, capitalisation | Owner, Legal | Product `renewal_rule` mandatory: required components, `new_term_basis` (`RENEWAL_DATE`/`PREVIOUS_MATURITY`), `max_renewals`, `principal_reduction_allowed`, `capitalisation`. Capitalisation additionally requires global `calc.capitalisation_permitted = true` (seeded **false** per SRS BR-INT-004). |
| OQ-13 | Customer ID requirements | Legal | `customer.accepted_id_types`, `customer.id_verification_required`, `customer.required_fields` — UNCONFIGURED → customer registration works with the SRS minimum (name + one primary phone), but **contract submission is refused** until `customer.id_verification_required` is set (BR-CUS-002 cannot be evaluated otherwise). |
| OQ-14 | Payment methods and reference rules | Owner, Accountant | `payment.methods` UNCONFIGURED → only `CASH` accepted until configured. Non-cash always requires a reference (FR-PAY-004, fixed). |
| OQ-15 | Accounting basis | Accountant | Cash-basis operational reporting only (AS-07). No general ledger (FR-FIN-010 Won't). |
| OQ-16 | Roles, approval thresholds, segregation of duties | Owner | Role matrix seeded from SRS §1.7/Appendix A as **proposed defaults**. `approval.loan_threshold` UNCONFIGURED → **every loan requires approval**. `cash.difference_tolerance` UNCONFIGURED → **every non-zero difference requires approval**. `cash.transfer_threshold` UNCONFIGURED → **every transfer requires approval**. `sod.cashier_cannot_release` seeded **true** (SRS proposed default, BR-AUT-003). |
| OQ-17 | Hosting, RPO/RTO | Technical admin | Docker Compose for Windows/Linux. Backup scripts provided; RPO/RTO not verified. |
| OQ-18 | Retention periods | Legal, Accountant | `privacy.retention` (customer years after last activity, message days) UNCONFIGURED → retention runs disabled. Once approved, a manager previews and requests a run; it executes only on owner approval. Financial, custody and audit records and issued documents are never deleted. |
| OQ-19 | Disposal channels, pricing approval, surplus handling | Owner, Legal, Accountant | Disposal methods RETAIL_SALE/AUCTION/SCRAP/OTHER. Surplus/deficit computed and snapshotted per SRS formula. `disposal.surplus_handling` UNCONFIGURED → surplus recorded with handling `PENDING_POLICY` and flagged in RPT-11; no automatic payout. |
| OQ-05 | Forfeiture procedure | Legal | `forfeiture.policy` (days after grace end, required notice types, waiting period, recent-payment exclusion days, legal-check required) UNCONFIGURED → **forfeiture is disabled** (FR-CFG-011 AC1). Never automatic (BR-FOR-001). |
| OQ-20 | Printer formats | Shop manager | PDF templates: A4 contract, A5 ticket/receipts. Thermal 80 mm **not implemented**. |
| OQ-21 | Notice channels | Owner, Legal | Notices are generated as PDF; delivery is recorded (method + date). Email/SMS delivery is available once the technical administrator configures EMAIL_BACKEND/SMS_BACKEND; customer reminders follow `notify.customer_reminders` (UNCONFIGURED → no customer is messaged) and only reach contacts with consent. |
| OQ-22 | Branches | Owner | Single branch seeded; every operational table carries `branch_id` and all queries are branch-scoped. |
| OQ-23 | Item categories and attributes | Owner | Categories are data (`item_categories` with JSON attribute schema). Development seed adds Gold/Jewellery/Electronics/Watches labelled ILLUSTRATIVE. |
| OQ-24 | Multiple active contracts per customer; exposure limit | Owner | `customer.max_active_contracts`, `customer.max_exposure` — UNCONFIGURED → treated as **no limit** (SRS: "within any configured limit"). |
| AS-09 | Time zone / business date | Technical admin | `business.timezone` technical setting, seeded `Asia/Phnom_Penh` (SRS proposed), changeable by SYSADMIN. Cut-off time not implemented (SRS default disabled). |
| AS-10 | Holiday calendar | Shop manager | `holidays` table; used only when product `maturity_adjustment = FOLLOWING_BUSINESS_DAY`. |
| FR-AUTH-010 | MFA | Owner | **Not implemented** in this release (Should). |
| Lost-ticket procedure | FR-RED-004 | Owner | Release with `lost_ticket = true` requires an `EXCEPTION_RELEASE`-style MANAGER review? **Not specified.** Implemented as: lost-ticket release requires an approved `EXCEPTION_RELEASE` request; a LOST_TICKET fee is charged only if configured on the product. |

## Interpretations made where the SRS was silent (need confirmation)

1. **M3 period accounting.** Periods are counted from the term start date; a settlement charges every period started up to the settlement date and moves `interest_paid_to` to the end of the last charged period. This reproduces E3 and avoids charging the same period twice after a partial payment.
2. **M4 flat charge base.** Flat interest is computed on the principal at the start of the term version, not on the reduced principal after partial payments.
3. **Origination fees deducted from disbursement** are settled by an internal `ORIGINATION_DEDUCTION` payment record (method `NETTED`, no cash movement) so the ledger keeps `due = charges − allocations`.
4. **Cash rounding** applies only to payoff-type amounts (redemption, renewal) paid in cash when the product defines `cash_rounding_unit`; the difference is posted as a `CASH_ROUNDING` charge (positive or negative), never hidden in interest (E16).
5. **Capitalisation (M5)** is modelled as a renewal option, not a separate accrual method: unpaid interest is moved to principal by a negative INTEREST charge and a positive PRINCIPAL charge, both referencing the renewal.
6. **Loan approval** is required when no threshold is configured, when principal > configured threshold, when LTV exceeds the limit, or when the customer is RESTRICTED. Blocked customers are refused outright (BR-CUS-003).

**Contract amendments (FR-CTR-011).** `contract.amendment_cost_increase_permitted` is seeded **false**, so amendments that would raise a customer's payoff are refused. Owner and legal adviser to confirm whether any cost-increasing amendment is ever allowed, and whether owner approval should apply to every amendment type.

**Opening float confirmation (FR-CSH-001).** `cash.opening_confirmation_required` is seeded **false**: floats from the previous closing are checked automatically, but a vault float opens on the cashier's own count. Owner to decide whether a second user must count every vault float. Opening differences use the same `cash.difference_tolerance` as closing.

**Number of approvers (FR-CFG-005).** `approval.multi_approver_rules` is seeded **empty**: every request needs one approver. Owner to decide which request types and amounts need two (or more) different approvers, e.g. `[{"request_type": "LOAN_LIMIT", "currency": "USD", "min_amount": "5000.00", "approvers": 2}]`. A shop with fewer eligible staff than the rule requires cannot complete those requests.

**Business-date cut-off (FR-CFG-007).** `business.date_cutoff` is **unset** (SRS default: disabled), so the business date is the calendar date in the shop time zone. If the owner sets one (e.g. "18:00"), postings at or after it count for the next business date, and cashier sessions should be closed before the cut-off.

**Mandatory two-step sign-in (FR-AUTH-010).** `auth.mfa_required_roles` is seeded **empty**: anyone may turn it on, nobody is forced. The SRS suggests roles with approval or administrative permissions — e.g. `["OWNER", "MANAGER", "SYSADMIN", "ACCOUNTANT"]`. Owner and technical administrator to decide; staff in those roles then need a phone with an authenticator app.

**Customer photographs (FR-CUS-010, OQ-13).** `customer.photo_permitted` is **unset**, so photographs cannot be taken or uploaded. Owner and legal adviser to decide whether photographing customers is permitted (consent, retention); once approved, the customer page offers webcam capture.

**Re-appraisal before renewal (FR-REN-007).** `renewal.reappraisal_required` is seeded **false**: staff may re-appraise items at renewal but are not forced to. Owner to decide whether some or all renewals need a fresh appraisal (e.g. for gold when prices move).

**Operating expenses (FR-CSH-006).** `expense.categories` is **unset**, so no expense can be recorded, and `expense.approval_threshold` is **unset**, so every expense would need manager approval. Owner and accountant to approve the list of petty-cash categories and the amount a cashier may pay without approval (per currency).

**Khmer translation review (FR-DOC-010, AS-04).** The Khmer interface text in `frontend/lib/locales/km.json` is a draft written without a native-speaking reviewer. Pawn and legal terms (e.g. ការលោះ redemption, រយៈពេលអនុគ្រោះ grace period, ចំនួនទូទាត់សរុប payoff, វេន cashier session) should be checked by a Khmer-speaking business user before staff rely on it; customer-facing Khmer documents additionally need the legal adviser.
