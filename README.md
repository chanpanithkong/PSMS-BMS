# PSMS-BMS

Pawn shop management application based on the draft PSMS-SRS-001 v0.9.

## Start locally

Install and start Docker Desktop. Copy .env.example to .env and enter a strong PostgreSQL password and an administrator password of at least 12 characters. For the database password, use URL-safe characters.

Run:

    docker compose up --build

Open http://localhost:3000 and sign in as admin with ADMIN_PASSWORD. The API documentation is available at http://localhost:8000/docs.

PostgreSQL data persists in the postgres_data volume. Alembic initializes the database when the backend starts.

## Initial workflow

1. Sign in as admin and create a manager, loan officer, cashier and custodian under Staff.
2. Create a draft loan product using the business-approved currency, annual rate (fraction), maximum loan-to-value ratio (fraction), term in days and fixed fee. A different authorized manager must approve it.
3. Register a customer and appraise a pawn item. Create a draft contract using the approved product.
4. A different authorized manager approves the contract.
5. The cashier opens a session, activates the contract, and disburses the loan. Bank/wallet postings require a reference.
6. The custodian confirms physical intake.
7. Review the payoff quote and record repayments. After full settlement, the custodian confirms the ticket and recipient to release the item.
8. Close the cash session with the counted amount.

The ticket identifier uses PS- followed by the six-digit contract ID.

## Current scope

This is a development foundation, with branch-scoped records, role checks, password hashing, database-backed sessions, cash movements, charge and payment allocation ledgers, item intake/release, dashboard and audit events.

The SRS is a draft with outstanding policy decisions. The current calculator implements simple annual interest on outstanding principal using actual days/365, rounding half-up to two decimals, with a fixed initial fee and allocation in fee/overdue/interest/principal order. Products must be explicitly created and approved. The calculation method and allocation order are fixed in this version and must be extended/approved before operational use.

Remaining SRS work includes configurable calculation and renewal policies, grace/overdue charges, multi-item contracts, forfeiture/disposal approvals, sensitive identification details and document storage, payment reversals, refunds, cash variance approvals, financial exports, account and permission administration, MFA/throttling, notices, background processing and comprehensive acceptance/integration testing.

The Docker configuration binds services to localhost for development. Production requires TLS, secure cookies, protected secrets, backups, monitoring and validated business policies.
