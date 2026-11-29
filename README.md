# PSMS — Pawn Shop Management System

Full-stack pawn shop system built from **PSMS-SRS-001 v0.9** (draft, not approved): customers, pledged items,
versioned loan products, an exact-decimal calculation engine (methods M1–M4 + M5 capitalisation), contracts,
disbursement, repayments, renewals, redemption and controlled item release, custody and stock counts, maturity and
overdue collections, controlled forfeiture and disposal, cashier sessions and reconciliation, approvals with
segregation of duties, documents (PDF), reports (Excel/PDF), notifications and an append-only audit trail.

> **Business policy is not approved.** Interest methods, rates, fees, allocation order, grace and overdue rules,
> forfeiture procedure and thresholds are configurable and ship **unconfigured**; dependent workflows are refused until a
> business owner approves them. See [docs/OPEN_BUSINESS_DECISIONS.md](docs/OPEN_BUSINESS_DECISIONS.md). No legal
> compliance is claimed.

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, shadcn/ui-style components on Radix, Lucide, React Hook Form + Zod, TanStack Table |
| Backend | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, WeasyPrint, openpyxl |
| Database | PostgreSQL 16 (NUMERIC money, CHECK constraints, partial unique indexes, immutability triggers) |
| Runtime | Docker Compose: `db`, `backend` (API), `worker` (jobs, daily evaluation), `frontend` |

## Quick start (Windows with Docker Desktop, or Linux)

```powershell
Copy-Item .env.example .env      # then fill in the secrets (see docs/INSTALLATION.md)
docker compose up -d --build
```

Open http://127.0.0.1:3000 (or the `PSMS_HTTP_PORT` you set) and sign in as `sysadmin` with `INITIAL_ADMIN_PASSWORD`;
you must change it at first sign-in. To try the full workflow on a **development** database with illustrative SRS
example values:

```powershell
docker compose exec backend python -m app.seed_demo
```

To add about two months of illustrative trading history on top (customers, pawns, repayments, renewals, redemptions,
cash sessions and expenses, all posted through the API with back-dated business dates), start a temporary test-mode
API inside the container and point the generator at it, then restart the backend to remove it:

```powershell
docker compose exec -d -e APP_ENV=test -e API_RATE_PER_MINUTE=0 backend uvicorn app.main:app --host 127.0.0.1 --port 8001
docker compose exec backend python -m app.seed_history --days 70 --base-url http://127.0.0.1:8001
docker compose restart backend
```

## Documentation

| Document | Content |
|---|---|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Installation, Docker, environment configuration, first-run configuration |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Modular monolith, layers, financial model, approvals |
| [docs/DATABASE.md](docs/DATABASE.md) | Entities, constraints, immutability, migrations |
| [docs/API.md](docs/API.md) | REST conventions, errors, idempotency, endpoint groups |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Counter workflows by role |
| [docs/SECURITY.md](docs/SECURITY.md) | Authentication, RBAC, data protection, hardening checklist |
| [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) | Backup, restore, scheduling, drills |
| [docs/TESTING.md](docs/TESTING.md) | Test suites and how to run them |
| [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) | Phases |
| [docs/REQUIREMENTS_TRACEABILITY.md](docs/REQUIREMENTS_TRACEABILITY.md) | Status of all 160 functional requirements |
| [docs/OPEN_BUSINESS_DECISIONS.md](docs/OPEN_BUSINESS_DECISIONS.md) | Unresolved policies and how the software treats them |
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | What is done, verified and outstanding |

## Repository layout

```
backend/   app/{core,calc,models,services,api/v1,documents,reports}, migrations/, tests/
frontend/  app/(auth), app/(app)/<module>, components/, lib/, e2e/
scripts/   backup.ps1, backup.sh, restore.sh
docs/      design, operations and traceability documents
```
