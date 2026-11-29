# Implementation status — 28 November 2026

Baseline PSMS-SRS-001 v0.9 (draft). The earlier prototype (commit `b95a65d`) was replaced: its data model (integer keys,
one role per user, one item per contract, fixed annual interest, unversioned products) could not express the SRS.

## Verified
| Check | Result |
|---|---|
| Backend tests (pytest, PostgreSQL 16) | **157 passed** — engine E1–E18, auth/RBAC/approvals, 16 end-to-end API workflows, 6 contract-amendment tests, 6 opening-float tests, 4 concurrency tests, role × route permission matrix, 5 property-based engine tests, email/SMS + password reset, retention, Khmer documents, backup encryption, 5 multi-approver tests, 2 branch-isolation tests, 3 report-paging tests, 6 integrity-recompute tests, 2 location-hierarchy tests, 3 business-settings tests, 3 template tests, 3 session tests, 5 MFA tests, 4 background-export tests, 1 customer-photo test, 4 re-appraisal tests, 4 expense tests, 1 language test, 1 report-date test, 3 rate-limit tests |
| Playwright E2E against the Docker stack | **4 passed** — workflows 1, 2, 4, 5 through the real UI |
| Frontend | `tsc` strict clean, ESLint 0 errors, `next build` 56 routes |
| Docker Compose | db, backend, worker, frontend all healthy on Docker Desktop (Windows) |
| Documents | Worker generated contract, ticket, loan, payment and redemption PDFs (WeasyPrint, Noto fonts); PDF report export |
| Migrations | upgrade → downgrade → upgrade on empty PostgreSQL |
| Backup/restore | `backup.ps1` dump restored into a scratch database; integrity check clean |

## Phase summary
| Phase | Status |
|---|---|
| 1 Foundation (Docker, FastAPI, Alembic, auth, RBAC, audit, approvals, shell, dashboard) | Done (MFA not implemented) |
| 2 Customers & items (encrypted IDs, duplicates, documents, categories, appraisal, photos, locations, custody) | Done |
| 3 Contracts & engine (products with versioning/approval, settings with approval, M1–M4/M5, disbursement, contract/ticket PDFs) | Done |
| 4 Financial operations (repayments, allocation, idempotency, reversals with recalculation, refunds, waivers, renewals, redemption, release with SoD, exception release) | Done |
| 5 Custody & collections (maturing/overdue, daily evaluation job, contacts, notices, arrangements, incidents, stock counts) | Done |
| 6 Forfeiture & disposal (eligibility evidence, legal reference, owner approval, cancellation by payment, disposal approval, proceeds, surplus/deficit) | Done |
| 7 Cashier (sessions, denominations, blind count, movements, transfers with dual control, reconciliation, difference approval, reopen) | Done |
| 8 Reports (RPT-01…16, FIN-07, FIN-08, Excel/PDF, export audit, role dashboards) | Done (background export jobs not implemented) |
| 9 Administration (users, roles/permissions/bands, policies, products, categories, drawers, calendar, templates, notifications, audit search/export) | Done |
| 10 Quality & deployment | Partial — see "Outstanding" |

Requirement-level status: [docs/REQUIREMENTS_TRACEABILITY.md](docs/REQUIREMENTS_TRACEABILITY.md) — 158 implemented,
1 partial (FR-INV-003: inter-branch transfers do not apply to a single branch), 0 not implemented, 1 Won't (SRS) of 160
functional requirements.

## Outstanding
* **Business decisions** (docs/OPEN_BUSINESS_DECISIONS.md): all policies ship unconfigured (including customer reminders
  and data retention); legal wording of templates is a placeholder.
* **Configuration on the server:** email (SMTP) and SMS gateway credentials, `PUBLIC_BASE_URL`, a TLS certificate, a
  backup encryption key.
* **Testing gaps:** a 20,000-contract batch run (NFR-PERF-006 extrapolated), load test on the production server,
  security scans (ZAP, Bandit, pip-audit), frontend component tests, UI E2E for renewal and forfeiture.
* **Operations:** WAL/PITR, host disk encryption, off-site backup copy in a separate account, monitoring/alerting,
  independent penetration test.

## Development data
`python -m app.seed_demo` loads SRS §4.5.6 **illustrative** values (labelled, refused in production) and prints demo
user passwords once.
