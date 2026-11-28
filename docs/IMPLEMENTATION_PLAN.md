# Implementation Plan

Baseline: PSMS-SRS-001 v0.9 (draft). Unresolved policies: see `OPEN_BUSINESS_DECISIONS.md`.
Traceability: `REQUIREMENTS_TRACEABILITY.md`. Live status: `../IMPLEMENTATION_STATUS.md`.

## Starting point

The repository contained an early prototype (commit `b95a65d`): one 75 KB FastAPI module, integer keys, a single
role per user, one item per contract, a fixed annual-interest calculation, `NUMERIC(18,2)` money and an
un-versioned product. Its data model cannot express the SRS (versioned contract terms, M1–M4 methods, multi-role
RBAC with amount bands, UUID keys, branch scope on every table, the approval catalogue). The prototype is kept in
Git history; the system is rebuilt on the SRS data model (§8) and API (§9). Useful prototype ideas retained:
same-origin API proxy, Fernet-encrypted ID numbers, immutable document register, WeasyPrint + Noto fonts.

## Phases

| Phase | Scope | Exit criteria |
|---|---|---|
| 1 Foundation | Repo structure, Docker, PostgreSQL, FastAPI app, config, errors, request ID, logging, Alembic, auth (login/logout/password/lockout/sessions/CSRF), RBAC seed from Appendix A, audit, approvals core, Next.js shell (sidebar, top bar, search, login), dashboard | Migration applies on empty PG; auth + permission tests pass; UI login works |
| 2 Customers & items | Customers, contacts, encrypted IDs (masked/reveal audited), duplicates, documents, status; categories with attribute schema; items, appraisal, photos, serial warning; locations; custody movements | API tests for duplicate rules, masking, item status model |
| 3 Contracts & engine | Calculation engine (E1–E18), products (versioned, approval), settings with approval, contracts (draft→submit→approve→activate), terms versions, numbering, disbursement, intake, contract/ticket PDFs | E1–E18 unit tests; disbursement workflow API test |
| 4 Financial operations | Quotes, payments (partial/full), allocation, receipts, idempotency, reversals (+recalc), refunds, renewals (+new terms), redemption, release (SoD), exception release, fee waiver | E10/E11, TST-033/034/045/062 style tests |
| 5 Custody & collections | Maturity/overdue lists, derived conditions, daily evaluation job, contact logs, notices, arrangements, incidents, stock counts | Job idempotency test, count variance test |
| 6 Forfeiture & disposal | Eligibility, review (+legal check), approval, disposal request/approval, disposal + proceeds + surplus snapshot | Workflow test incl. BR-FOR-003 cancel by payment |
| 7 Cashier | Drawers, sessions, movements, insufficient cash, transfers (dual confirm + approval), close/reconcile, difference approval, reopen | TST-055/057/059 style tests |
| 8 Reports | RPT-01…16 JSON/PDF/XLSX, export audit, dashboards per role | Report totals = engine totals |
| 9 Administration | Users/roles/permissions UI, settings UI, templates, notifications centre, audit search/export | Authorisation matrix test |
| 10 Quality & deployment | Playwright critical journeys, security review, compose prod/dev, backup/restore scripts verified, docs | Compose up on Docker Desktop; backup+restore drill |

Each phase: implement → run tests → fix → update traceability and status.
