# Database

PostgreSQL 16, 57 tables, created by Alembic migrations `0001_initial_schema` and `0002_renewal_reversal`
(`backend/migrations`). Models: `backend/app/models/*.py`. Conventions per SRS §8.1: UUID primary keys (bigint identity for
append-only movement/audit tables), `branch_id` on operational tables, money `NUMERIC(18,4)` (posted values rounded to the
currency minor unit), rates `NUMERIC(12,8)`, enumerations as text with CHECK constraints, `ON DELETE RESTRICT`.

| Group | Tables |
|---|---|
| Auth & approvals | branches, users (MFA columns — migration 0006), roles, permissions, user_roles, role_permissions (amount bands), auth_sessions, approval_requests (required_approvals), approval_decisions (one immutable row per approval — migration 0004), audit_logs |
| Configuration | settings (versioned, approval-linked), numbering_sequences, holidays, loan_products (code+version), product_fees, item_categories (JSON attribute schema), storage_locations, cash_drawers, document_templates (logo_file_id — migration 0005) |
| Customers | customers, customer_identifications (encrypted number, keyed hash, last4), customer_contacts, customer_documents, contact_logs, stored_files |
| Items & custody | pawn_items, item_appraisals (contract_id, business_date for re-appraisal — migration 0007), item_photos, item_movements, item_incidents, stock_counts, stock_count_lines |
| Contracts | pawn_contracts, contract_items, contract_terms (insert-only full parameter copy), contract_renewals, contract_amendments (request, before/after, effective date, resulting term version), customer_notices, payment_arrangements |
| Ledger | loan_charges (debit ledger), payments, payment_allocations, payment_reversals, refunds |
| Release / forfeiture | item_releases, forfeiture_reviews, disposal_approvals, item_disposals, disposal_proceeds |
| Cash | operating_expenses (migration 0008; EXPENSE approval type, expense.* permissions granted to existing roles), cashier_sessions (statuses include PENDING_OPENING and CANCELLED; opening reference amount, second-user confirmer, opening approval — migration 0003), cash_movements, cash_transfers, cash_reconciliations (generated difference column) |
| System | notifications, document_records, jobs (outbox), idempotency_keys, daily_evaluations |

## Key integrity rules
* Balances are derived: `due(c,k) = Σ active charges − Σ active allocations` (no editable balance columns).
* `uq_contract_item_active` (one active contract per item), `uq_session_open_cashier` / `uq_session_open_drawer`,
  `uq_product_one_active`, `uq_ident_type_hash` (unless an override reason exists), `uq_release_contract_active`,
  `ck_approval_not_self`, `ck_transfer_dual`, positive-amount checks.
* Trigger `psms_guard_immutable` blocks UPDATE/DELETE on audit_logs, item_movements, cash_movements, contract_terms,
  document_records, payment_reversals, item_disposals, disposal_proceeds, and allows only status changes on
  loan_charges, payment_allocations and payments.
* Posting transactions lock rows in fixed order: contract → cashier session → numbering sequence.

## Migrations
Applied automatically at backend start (`alembic upgrade head`). Create new ones with
`alembic revision --autogenerate -m "..."` against a development database and review before committing.
