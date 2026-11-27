# Implemented REST routes

Use /api/v1 as the prefix. FastAPI serves the runtime schema at /openapi.json.

| Method | Route | Handler |
|---|---|---|
| GET | /health/live | live |
| POST | /auth/login | login |
| GET | /auth/me | me |
| POST | /auth/logout | logout |
| GET | /customers | customers |
| POST | /customers | create_customer |
| GET | /items | items |
| POST | /items | create_item |
| GET | /loan-products | products |
| POST | /loan-products | create_product |
| POST | /loan-products/{ident}/approve | approve_product |
| GET | /contracts | contracts |
| POST | /contracts | create_contract |
| POST | /contracts/{ident}/submit | submit |
| POST | /contracts/{ident}/activate | activate |
| GET | /contracts/{ident}/quote | payoff |
| POST | /contracts/{ident}/payments | pay |
| POST | /items/{ident}/intake | intake |
| POST | /contracts/{ident}/release | release |
| GET | /payments | payments |
| GET | /cashier-sessions | cash_sessions |
| POST | /cashier-sessions | open_cash |
| POST | /cashier-sessions/{ident}/close | close_cash |
| GET | /users | users |
| POST | /users | create_user |
| GET | /audit-logs | audits |
| GET | /dashboard | dashboard |
| GET | /lifecycle-policies | policies |
| POST | /lifecycle-policies | create_policy |
| POST | /lifecycle-policies/{ident}/approve | approve_policy |
| GET | /contracts/{ident}/renewal-quote | renewal_quote |
| POST | /contracts/{ident}/renewals | renew |
| POST | /contracts/{ident}/notices | notice |
| POST | /contracts/{ident}/forfeiture-review | request_forfeiture |
| POST | /contracts/{ident}/disposal-request | request_disposal |
| GET | /approval-requests | approvals |
| POST | /approval-requests/{ident}/approve | approve_request |
| POST | /approval-requests/{ident}/reject | reject_request |
| POST | /contracts/{ident}/disposals | dispose |
| GET | /reports/financial | financial |
| GET | /reports/financial/export | export_financial |
| POST | /items/{ident}/movements | transfer_item |
| GET | /items/{ident}/history | item_history |
| POST | /payments/{id}/reversal-requests | Request reversal of an eligible regular payment |
| POST | /payments/{id}/refund-requests | Request payout of the remaining reversal liability |
| POST | /approval-requests/{id}/refund | Pay an approved refund |

| GET | /documents | List branch-issued document metadata, optionally filtered by contract_id |
| GET | /documents/{id}/pdf | Retrieve an archived PDF and audit the copy |
| GET | /work-queue | List branch tasks available to the current role |
