# API

REST under `/api/v1` (150 operations). The browser calls it through the Next.js same-origin proxy. Interactive OpenAPI
documentation: `/api/docs` when `EXPOSE_DOCS=true` and not in production (development compose publishes port 8000).

## Conventions (SRS §9.1)
* JSON snake_case; money and rates are **decimal strings**; floats are rejected; unknown request fields → 422.
* Auth: session cookie + `X-CSRF-Token` header on POST/PUT/PATCH/DELETE.
* `Idempotency-Key` header (UUID) required on disbursement, payments, redemption, renewals, release, reversal requests,
  refunds, transfers, session close and disposals. A replay returns the stored response (`Idempotent-Replay: true`);
  the same key with a different body → 422 `IDEMPOTENCY_KEY_REUSED`; concurrent duplicate → 409 `REQUEST_IN_PROGRESS`.
* Pagination `page`, `page_size` (≤100), response `{items, page, page_size, total}`; `sort=field,-field` where supported.
* Errors: RFC 9457 `application/problem+json` with `code`, `detail`, `request_id`, optional `rule_id` and `errors[]`.
  Codes: VALIDATION_ERROR, BUSINESS_RULE_VIOLATION (incl. `POLICY_NOT_CONFIGURED`), INSUFFICIENT_CASH, SESSION_NOT_OPEN,
  INVALID_STATE, STALE_VERSION, POSSIBLE_DUPLICATE, APPROVAL_REQUIRED, SELF_APPROVAL_NOT_ALLOWED, PERMISSION_DENIED,
  NOT_FOUND, RATE_LIMITED, UNAUTHENTICATED, ACCOUNT_LOCKED, PASSWORD_CHANGE_REQUIRED, CSRF_FAILED, INTERNAL_ERROR.

## Endpoint groups
| Group | Paths |
|---|---|
| Auth | `/auth/login`, `/auth/logout`, `/auth/me`, `/auth/password/change`, `/auth/me/language` (PUT), `/auth/sessions`, `/auth/sessions/{id}/revoke`, `/auth/login/mfa`, `/auth/mfa` (+ `/setup`, `/enable`, `/recovery-codes`, `/disable`), `/users/{id}/mfa/reset`; administrators: `/sessions`, `/sessions/{id}/revoke`, `/users/{id}/sessions/revoke` |
| Users & roles | `/users`, `/users/{id}`, `/users/{id}/status|unlock|reset-password`, `/roles`, `/roles/{id}/permissions`, `/permissions` |
| Expenses | `/expense-categories`, `/expenses` (POST with Idempotency-Key; GET), `/expenses/{id}/cancel`; report FIN-09 |
| Re-appraisal | `/contracts/{id}/items/{item_id}/reappraisals` (POST; shown in `/contracts/{id}/renewal-quote` `items`) |
| Branch | `/branch-profile` (GET; PUT by owner or SYSADMIN with reason) |
| Approvals | `/approval-requests`, `/approval-requests/{id}`, `/approval-requests/{id}/decision|cancel` (decision returns PENDING with `approvals` / `required_approvals` until enough distinct approvers have approved) |
| Settings | `/settings`, `/settings/{key}` (PUT), `/settings/public/runtime`, `/holidays`, `/document-templates` (+ `/placeholders`, `/{id}/preview?format=html|pdf`, `/{id}/logo`, `/{id}/activate`) |
| Customers | `/customers`, `/customers/{id}`, `/customers/{id}/status|identifications|documents|history`, `/identifications/{iid}/verify|reveal` |
| Items & inventory | `/items`, `/items/{id}`, `/items/{id}/photos|history|label|intake|movements|incidents|observations|disposal-requests|disposals`, `/item-categories`, `/storage-locations`, `/movements`, `/incidents`, `/stock-counts` |
| Products | `/loan-products`, `/loan-products/{id}/submit|new-version|retire` |
| Contracts | `/calculations/preview`, `/contracts`, `/contracts/lookup`, `/contracts/{id}`, `/submit`, `/activate`, `/cancel`, `/quote`, `/ledger`, `/timeline`, `/fee-waivers`, `/statement`, `/amendments` (GET history, POST request → CONTRACT_AMENDMENT approval) |
| Payments | `/contracts/{id}/payments`, `/contracts/{id}/redeem`, `/payments`, `/payments/{id}`, `/payments/{id}/reversal-requests`, `/refunds`, `/refunds/{id}/complete` |
| Renewals | `/contracts/{id}/renewal-quote`, `/contracts/{id}/renewals`, `/contracts/{id}/renewal-exception-requests` |
| Release | `/contracts/{id}/release-readiness`, `/contracts/{id}/release`, `/contracts/{id}/exception-release-requests`, `/releases`, `/releases/{id}/reverse` |
| Collections | `/collections/maturing`, `/collections/overdue`, `/contracts/{id}/contact-logs|notices|arrangements`, `/contact-logs`, `/notices`, `/jobs/daily-evaluation` |
| Forfeiture | `/forfeiture/eligible`, `/contracts/{id}/forfeiture-reviews`, `/forfeiture/reviews`, `/forfeiture/items`, `/disposals` |
| Cashier | `/cash-drawers`, `/cashier-sessions`, `/cashier-sessions/current`, `/{id}/close|reopen|confirm-opening|cancel-opening`, `/cash-transfers`, `/{id}/confirm|cancel`, `/reconciliations/daily` |
| Reports | `/reports`, `/reports/{code}/exports` (background, 202), `/reports/exports/mine`, `/reports/exports/{id}/download`, `/reports/{code}/runs` (`format` json/xlsx/pdf; `sort`, `order`, `page`, `page_size` — exports ignore paging), `/dashboard`, `/work-queue` |
| Documents | `/documents`, `/documents/{id}/pdf`, `/documents/{id}/reprint` |
| Other | `/search`, `/notifications`, `/notifications/mark`, `/audit-logs`, `/audit-logs/export`, `/health/live`, `/health/ready` |

Example (SRS §9.3, E10) — `POST /api/v1/contracts/{id}/payments` with `Idempotency-Key`:
`{"amount": "100.00", "currency": "USD", "method": "CASH", "cashier_session_id": "…"}` → 201 with
`allocations` INTEREST 10.0000 / PRINCIPAL 90.0000, `balances_after.PRINCIPAL` 410.0000, `interest_paid_to` 2027-03-21.
