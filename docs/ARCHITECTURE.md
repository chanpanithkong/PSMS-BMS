# Architecture

Baseline: PSMS-SRS-001 v0.9, sections 2, 7, 8, 9. Modular monolith (SRS §2.1).

```
Browser ──HTTPS──▶ Next.js (frontend/)          no database access, no authoritative maths
                     │  /api/v1/* proxied server-side (route handler) with the user's cookies
                     ▼
                  FastAPI (backend/app)          /api/v1, RFC 9457 errors, OpenAPI
                     │  routers → services → calculation engine (pure) → SQLAlchemy
                     ▼
                  PostgreSQL 16                   system of record, constraints, row locks
                     ▲
                  Worker (backend/app/worker.py)  daily evaluation, notifications, integrity checks
                     │                            jobs table claimed with FOR UPDATE SKIP LOCKED
                  File storage (volume)           customer documents, item photos, generated PDFs
```

## Backend layout (`backend/app`)

| Package | Responsibility (SRS §7.1) | Must not |
|---|---|---|
| `core/config.py` | Environment configuration (pydantic-settings) | hold secrets in code |
| `core/db.py` | Engine, session factory, declarative base, UUID PK mixin | — |
| `core/security.py` | Argon2id hashing, password policy, session tokens, CSRF, Fernet encryption + keyed hash for ID numbers | log secrets |
| `core/errors.py` | `ApiError` → RFC 9457 problem responses with `code`, `rule_id`, `request_id` | expose stack traces |
| `core/deps.py` | Authentication dependency, `require("perm.code")`, CSRF check, branch scope | be bypassed |
| `core/audit.py` | Append-only audit writer (same transaction as change) | update or delete |
| `core/idempotency.py` | `Idempotency-Key` store: request hash, replay of stored response | — |
| `core/numbering.py` | Concurrency-safe numbering (`numbering_sequences` row `FOR UPDATE`) | reuse numbers |
| `core/money.py` | Decimal helpers, currency minor units, decimal-string serialisation | use float |
| `core/storage.py` | `StorageBackend` interface, `LocalStorage` (S3 adapter pluggable) | expose public URLs |
| `calc/engine.py` | Pure calculation engine: dates, interest M1–M4, capitalisation, fees, overdue, rounding, allocation, quotes, renewal quotes, explanations | perform I/O |
| `models/*` | SQLAlchemy 2.x models per module | business decisions |
| `services/*` | Domain services: workflows, rules, transaction boundaries (SRS §8.16), audit + outbox writes | depend on HTTP |
| `api/v1/*` | FastAPI routers, Pydantic schemas, permission mapping per endpoint | contain business logic |
| `documents/` | Jinja2 HTML templates → WeasyPrint PDF; document register | compute money independently |
| `reports/` | Report catalogue RPT-01…RPT-16, openpyxl/PDF exporters using services + engine | use separate maths |
| `worker.py` | Scheduled jobs | run inside business transactions |

### Request pipeline
1. `RequestIdMiddleware` assigns `X-Request-ID`; structured JSON log line per request.
2. `SecurityHeadersMiddleware` sets CSP, X-Frame-Options, Referrer-Policy, nosniff; HSTS when `SECURE_COOKIES`.
3. `current_user` dependency validates the opaque session cookie (`psms_session`, HttpOnly, SameSite=Lax, Secure in prod) against `auth_sessions` (hash only), enforces idle and absolute timeout, and loads permissions.
4. State-changing methods require header `X-CSRF-Token` equal to cookie `psms_csrf` (double-submit).
5. `require("code")` checks permission; every non-public route declares one (a test enumerates routes and fails if a route lacks a mapping — FR-AUTH-005 AC1).
6. Services run inside one SQLAlchemy transaction (`with db.begin()` per request via dependency); locks in fixed order: contract → cashier session → numbering.

### Financial model (SRS §8.8–8.10)
* `loan_charges` = insert-only debit ledger (PRINCIPAL, INTEREST, FEE, OVERDUE, CASH_ROUNDING, WAIVER, WRITE_OFF).
* `payment_allocations` = credits per component; reversal sets `status = CANCELLED` and reverses charges posted by the payment (`reverses_charge_id`).
* `due(c,k) = Σ active charges − Σ active allocations`; payoff = Σ due + engine accrual for `(interest_paid_to, as_of]`.
* `interest_paid_to` / `overdue_charged_to` on the contract are caches updated only by posting services; they are recomputable from charges (integrity job).
* Money: `NUMERIC(18,4)`; posted amounts rounded once to currency minor unit; rates `NUMERIC(12,8)`; JSON money as decimal strings.

### Approval workflow
`approval_requests` (types per SRS §8.3 + `VALUATION_EXCEPTION`). Each type maps to an approval permission and an
executor in `services/approvals.py`; approval and execution happen in one transaction. Rules enforced server-side:
approver ≠ requester and ≠ creator of the underlying transaction (BR-AUT-002); approver holds the permission and an
amount band ≥ amount (`role_permissions.max_amount`, NULL = unlimited).

### Frontend layout (`frontend/`)
Next.js App Router, TypeScript strict, Tailwind v4, shadcn/ui-style components on Radix primitives, Lucide icons,
React Hook Form + Zod for forms, TanStack Table for server-paginated tables.

* `app/(auth)/login` — sign-in.
* `app/(app)/layout.tsx` — authenticated shell: collapsible sidebar (role-aware), top bar (global search, branch, business date, cashier session indicator, language, notifications, user menu), breadcrumbs.
* One route folder per module (customers, items, contracts, payments, renewals, redemption, collections, inventory, forfeiture, cashier, reports, approvals, documents, notifications, audit, settings/*).
* `app/api/v1/[...path]/route.ts` — server-side proxy to FastAPI so cookies remain first-party and HttpOnly.
* `lib/api.ts` — typed fetch client, CSRF header, Problem Details parsing; `lib/i18n` — message catalogue (en; km scaffold).
* The UI displays backend-calculated quotes only; money inputs are decimal strings.

### Deployment
`compose.yaml`: `db` (postgres:16, volume `pgdata`), `backend` (migrations on start, uvicorn), `worker`, `frontend`
(Next standalone). All `restart: unless-stopped`, health checks, secrets from `.env`. `compose.dev.yaml` overrides
for hot reload. Backups: `scripts/backup.ps1|sh` (pg_dump custom format + file volume tarball) and restore scripts.
