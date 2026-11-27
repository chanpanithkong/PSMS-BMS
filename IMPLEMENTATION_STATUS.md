# Implementation status

The existing Next.js application in fontend/ calls the FastAPI service through a same-origin proxy. PostgreSQL holds the operational ledger. See docs/API_DOCUMENTATION.md and docs/DATABASE_DESIGN.md for the implemented interfaces.

## Delivered in this iteration

- Source-ID traceability inventory with SRS test references where recoverable from the extracted rows.
- Decimal calculation service and executable examples E1–E18. Existing annual interest and payment allocation call the service. Other methods are currently available only as arithmetic functions.
- Custodian item transfers with row locking, audit events, previous/destination locations and a history screen.
- Generated API inventory and field dictionary for current models.

## Verification boundary

The financial example suite runs without database dependencies. Production deployment, PostgreSQL migrations, concurrency, browser acceptance, restorative backups and the complete SRS test catalogue remain unverified. Docker engine access is denied to this execution account.

## Implementation sequence

1. Verify Compose startup, migrations and a complete two-user loan lifecycle in a disposable PostgreSQL database.
2. Version calculation methods and allocation rules on products and contract terms before enabling alternative methods in postings.
3. Complete permission keys, protected identity records, uploads, cashier reversals and refunds.
4. Finish scheduled processing, reporting, controlled disposal settlement and document generation.
5. Validate each traceability row against acceptance evidence, then run deployment and recovery drills.

Pending policy decisions include day-count basis, rounding increment, permitted lending rates and penalties, customer ID requirements, allocation order and surplus settlement. Capitalisation has no operational posting path. Double-entry accounting requires an explicit scope and recognition-policy decision under the SRS.

## Repayment corrections and daily evaluations

Migration 0003 adds repayment posting metadata, reversals and refunds. A different approver must authorize a reversal. New regular repayments can be reversed in reverse posting order while collateral remains unreleased. Reversal restores the previous accrual date and cancels the payment's allocations in balance queries. For an open original cash session it writes a compensating movement. Otherwise it records a refund liability, payable in full through a separate approval. Existing payments lacking posting metadata, renewal corrections, partial refunds and post-release exceptions remain pending.

Migration 0004 adds contract/day maturity evaluations. A Compose worker refreshes current-day snapshots every five minutes. Maturity, grace and overdue boundaries are shared with contract lists and dashboard counts. This worker records evaluations only. Outbound notice delivery remains pending.

Run the integration workflow against a disposable PostgreSQL database. Local verification: four unit test methods passed, one PostgreSQL correction test skipped because the engine pipe denied access. No migrations or financial postings were executed against the user's database.

## Private files

Migration 0005 adds attachment metadata. Customer files accept PDF, JPEG and PNG. Item photos accept JPEG and PNG. The API limits uploads to 10 MiB, checks the file structure, generates private storage keys, scopes access by role and branch, and audits upload and download. The browser streams the upload through the Next.js proxy. A named volume persists file bytes separately from the database. Back up both volumes together. This development storage adapter and its HTTP workflow still need runtime testing. Malware scanning, retention policy enforcement and S3 integration remain pending.

## Counter documents and work queue

Migration 0006 registers immutable PDF bytes, a checksum, the template version, issuing user and original field values. New activations issue a contract and barcode ticket. New payments, renewals and item releases issue their corresponding receipts or agreement in the same transaction. Staff can open the original PDF from Documents. Historical postings lack issue-time snapshots and are not backfilled. Version 1 provides English operational templates. Confirm legal wording, language requirements and printer layout before operational deployment.

The work queue lists pending approvals, disbursements, intakes, releases and approved refunds for the signed-in role and branch. Each entry opens the associated record. Delivery via external notification providers and editable/approved templates remain pending.

## Account maintenance

Signed-in staff can change their passwords. Password changes revoke the user's sessions. Owners can deactivate other non-owner staff, with a recorded reason. Sign-out clears loaded workstation records. Role-aware navigation suppresses inaccessible report, approval, audit and staff screens. The API integration test exercises password rotation and session revocation when a disposable PostgreSQL runtime is available.

## Frontend-first continuation

Added guided contract draft creation, searchable customer selection, eligible-collateral selection, customer profile and masked identification, category-specific appraisal forms, contract ledger and cashier reconciliation detail, status filtering, sortable/paged tables, collapsible navigation, modal keyboard handling, and an operational report catalogue. Print-template drafts support owner-supplied text and separate approval. Migration 0007 supports the identity, appraisal and template records. Configure a Fernet key in PSMS_ID_KEY before recording identification.

Cash difference requests now freeze the session pending manager approval; rejection reopens it for correction. All nonzero differences require approval until a business threshold is confirmed. Migration 0008 adds location-based inventory count snapshots, item observations and separate reviewer closure. Counts record discrepancies without automatically changing custody.

The contract wizard was exercised in a browser against an isolated test fixture and successfully submitted a draft. The added catalogue provides current-state operational report views and basic period filters; historical ageing, all SRS filters, complete financial formulas, approved Khmer templates, exact permissions and production integration remain pending. Inventory counts are location snapshots and do not yet enforce a physical movement freeze or unexpected-item reconciliation.

## Collections and navigation

The collections screen shows active contracts due in the next 30 days or already past maturity, with grace dates, current payoff, notice history and follow-up actions. Contract details include recorded renewals, notices and links to archived documents. Managers can change customer status with an audited reason; new contracts continue to require an active customer. Related screens are grouped in the sidebar. The collections payoff reflects the current calculation policy; historical payoff and outbound notification scheduling remain pending.

## Dashboard and staff controls

Added a seven-business-date financial activity chart grouped by currency, showing disbursements, net repayments after reversals and active outstanding principal. Charts require financial reporting access. Owner-only staff role changes require a reason, revoke existing sessions and block changes while cash sessions remain unresolved. Inactive staff can be reactivated with an audit reason. Payment detail now displays component allocations, refund liability and archived receipts. Fine-grained custom permission editing remains pending.

## Verified development data

The running local API accepted the demo seed. Read-back confirmed 8 customers, 8 items, 8 contracts (4 active, 2 draft, 1 approved and 1 redeemed), 4 payments and 15 issued documents. A second run kept the same contract IDs and counts. This verifies a real local posting and document workflow, although full integration acceptance remains pending.

## Tailwind and shadcn-style component integration

The frontend now has a shared Tailwind v4 theme and reusable UI components in fontend/components/ui, with semantic shadcn-compatible color tokens, data slots and components.json. Buttons, inputs, native selects, cards, badges, tables and dialogs are used across the staff screens. The shadcn registry CLI and third-party dependencies could not be downloaded because npm access is restricted; the local components use native React and browser primitives. The latest production build and lint passed, and the sign-in layout was visually verified at port 3001. The older running backend did not expose the chart endpoint, so the dashboard falls back to its real financial summary.
