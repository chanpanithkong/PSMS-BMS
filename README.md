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
## Lifecycle extension

Before creating contracts for a new product, create and separately approve its lifecycle policy.
The policy controls grace days, renewal limits and whether forfeiture is available. Renewals settle
outstanding charges and extend maturity by the configured term, starting from the later of the current
maturity and business date. Record delivered notices with evidence before requesting forfeiture.
Forfeiture and disposal requests require a separate approver. Disposal records proceeds and the
surplus/deficit snapshot, but does not settle the customer's surplus claim or post disposal cash.
Financial reports provide currency-separated totals and downloadable Excel/PDF summaries.

Pending: complete policy/versioning rules, overdue charge calculations, reversals/refunds, disposal
cash and surplus settlement, comprehensive security and acceptance testing. The Docker engine
is running but the execution account was denied access to its named pipe, preventing integration testing.

## Corrections and private files

Under Payments, request a reversal with a reason. Another authorized manager or owner reviews it in Approvals. If a liability remains after reversal, a cashier can request a refund. Following approval, use Pay refund to record a payout. Financial reports show net payments and paid refunds by currency.

Use Files on a customer or item row to upload or download private documents and photos. Run migrations through the Compose backend startup. Keep backups of both the PostgreSQL database and the private_files volume. The worker maintains daily maturity snapshots.

## Counter printing

Use Documents to open and print an issued PDF. The archive starts with transactions posted after migration 0006. A PDF rendering failure rolls back the associated posting. Docker installs native Pango libraries and Noto fonts for WeasyPrint. The English development template requires business-owner review.

Use Work queue to find transactions awaiting your role. Open record navigates to the exact contract, approval, product or item.

## Development sample data

With the backend running on localhost:8000, run:

    python scripts/seed_demo.py

This creates eight fictional customers and pledged items, eight contracts across draft, approved,
active and redeemed states, four repayments, and their issued documents. The two practice loan
products use zero interest and zero fees. All sample customer, item and product names are marked
DEMO. The script creates a separate demo manager and saves its randomly generated password in
the Git-ignored .user_credentials.demo file. Re-running the script against the same records skips
existing fixture cases. Run only against a development database.
