# Requirements Traceability — PSMS-SRS-001 v0.9

Status: **Implemented** = behaviour present in the backend service and API (and UI where applicable); where the evidence names a test, it is covered by an automated test — otherwise it is implemented but not separately tested; **Partial** = implemented with the stated gap; **Not implemented** = absent. Evidence names the module or test. Business policies remain configurable and unapproved — see OPEN_BUSINESS_DECISIONS.md.

Summary: Implemented: 158, Partial: 1 (FR-INV-003, inter-branch transfers not applicable to a single branch), Not implemented: 0, Won't (SRS): 1 (of 160 functional requirements).

| ID | Title | Priority | Status | Evidence / gap |
|---|---|---|---|---|
| FR-AUTH-001 | Login | Must | Implemented | services/auth.login; tests test_login_generic_error, test_lockout |
| FR-AUTH-002 | Logout | Must | Implemented | auth.logout; test_logout_revokes_session |
| FR-AUTH-003 | User management | Must | Implemented | auth.create_user/update_user/set_status/unlock; test_deactivation_revokes_sessions, test_cannot_change_own_roles_or_status |
| FR-AUTH-004 | Password reset | Must | Implemented | Administrator reset with forced change (test_temporary_password_must_be_changed). Self-service reset by email when email is configured: single-use, hashed link valid 30 minutes, no account enumeration, every session revoked, audited (`/auth/password-reset/*`, pages /forgot-password and /reset-password; test_messaging.py) |
| FR-AUTH-005 | Role-based access control | Must | Implemented | core/deps.require on every route; test_every_route_has_permission_mapping |
| FR-AUTH-006 | Permission management | Must | Implemented | auth.set_role_permissions/create_role (copy template, reason for sensitive, owner notified, sessions revoked on reduction); Settings → Roles |
| FR-AUTH-007 | Session security | Must | Implemented | HttpOnly SameSite cookies, Secure flag via SECURE_COOKIES, idle (15 min) and absolute (10 h) timeout, CSRF double-submit (test_csrf_required). Active sessions page: users see their live sessions (this device marked) and end others; administrators (user.manage) see every live session in the branch, end one or sign a user out everywhere, with a reason, audited; ended sessions stop working at once (`test_sessions.py`). Deliberate design deviation: server-side opaque sessions instead of access/refresh token rotation — revocation is immediate and no token can outlive it (see SECURITY.md). |
| FR-AUTH-008 | Login throttling and lockout | Must | Implemented | auth.check_rate + lockout after 5 failures; test_lockout_after_five_failures, test_login_rate_limit_per_user |
| FR-AUTH-009 | Password policy | Must | Implemented | security.password_problems (length 12, deny-list), Argon2id |
| FR-AUTH-010 | Multi-factor authentication | Should | Implemented | TOTP (RFC 6238, verified against the RFC test vector) with any authenticator app; secret encrypted at rest; codes single-use with ±30 s drift. `auth.mfa_required_roles` makes it mandatory per role: the password step returns only a signed, single-use challenge, and a required user not yet enrolled sets it up inside that step, so no session exists without a valid code (AC1). Ten recovery codes, single-use, stored only as keyed hashes (AC2). Bad codes count toward lockout. Users turn it on/off (off needs password + code, refused when required) and replace recovery codes; administrators reset a lost authenticator (signs the user out everywhere, not self). `test_mfa.py`. |
| FR-AUTH-011 | Branch-level access | Must | Implemented | branch_id on all operational records; every query filtered by actor.branch_ids. `test_branch_isolation.py` creates a second branch and calls every GET endpoint with branch A ids as a branch B owner (none reveal branch A data), and refuses writes on branch A records. It found the audit log unscoped — fixed (branch-less entries visible to SYSADMIN and AUDITOR only). Single-branch release: no branch management screen. |
| FR-AUTH-012 | Transaction approval workflow | Must | Implemented | services/approvals (permission, band, BR-AUT-002 exclusions, execute in same transaction); test_self_approval_blocked, workflow tests |
| FR-AUTH-013 | Audit logging of access events | Must | Implemented | audit of login/logout/failures/lockout/password/role changes; denied sensitive operations audited in deps.require |
| FR-CUS-001 | Customer registration | Must | Implemented | services/customers, api/v1/customers |
| FR-CUS-002 | Unique customer number | Must | Implemented | core/numbering FOR UPDATE sequence; test_numbering_pattern_setting |
| FR-CUS-003 | Contact information | Must | Implemented | services/customers, api/v1/customers |
| FR-CUS-004 | Identification information | Must | Implemented | Fernet-encrypted ID numbers, keyed hash, masked display, audited reveal; test_id_masking |
| FR-CUS-005 | Duplicate detection | Must | Implemented | customers.find_duplicates (ID, name+DOB, phone), manager override; test_duplicate_id_blocked |
| FR-CUS-006 | Customer search | Must | Implemented | customers.search (number, name Latin/Khmer, phone, contract/ticket, ID number with customer.id.view, audited); trigram indexes. Performance target not measured. |
| FR-CUS-007 | Customer profile and transaction history | Must | Implemented | services/customers, api/v1/customers |
| FR-CUS-008 | Active contracts and outstanding balances | Must | Implemented | services/customers, api/v1/customers |
| FR-CUS-009 | Customer documents | Must | Implemented | services/customers, api/v1/customers |
| FR-CUS-010 | Customer photograph | Could | Implemented | Webcam capture through the browser camera permission (AC1), with upload as fallback, on the customer page; stored as a PHOTO customer document, always sensitive, images only; shown at the top of the profile. Only when `customer.photo_permitted` is approved (unset by default, OQ-13). `test_customer_photo.py`. |
| FR-CUS-011 | Privacy and access restrictions | Must | Implemented | services/customers, api/v1/customers |
| FR-CUS-012 | Customer status and restrictions | Should | Implemented | customer status with reason; BR-CUS-003 in contracts.eligibility; test_blocked_customer_and_unverified_id |
| FR-ITM-001 | Item registration | Must | Implemented | services/items, api/v1/items |
| FR-ITM-002 | Item categories | Must | Implemented | services/items, api/v1/items |
| FR-ITM-003 | Serial numbers and identifying characteristics | Must | Implemented | services/items, api/v1/items |
| FR-ITM-004 | Condition assessment | Must | Implemented | condition grade/checklist; observations recorded separately after activation (item_appraisals) |
| FR-ITM-005 | Photographs | Must | Implemented | services/items, api/v1/items |
| FR-ITM-006 | Estimated market value | Must | Implemented | services/items, api/v1/items |
| FR-ITM-007 | Assessed collateral value | Must | Implemented | services/items, api/v1/items |
| FR-ITM-008 | Storage location | Must | Implemented | Location hierarchy and single current location; capacity warning. Parent must be an active location of the branch and never the location itself or a descendant (no loops); a location with active sub-locations cannot be deactivated; codes unique on rename. Locations screen is a collapsible tree with items held and items including sub-locations; location pickers show full paths. `test_locations.py`. |
| FR-ITM-009 | Item movement history | Must | Implemented | services/items, api/v1/items |
| FR-ITM-010 | Item status management | Must | Implemented | services/items, api/v1/items |
| FR-ITM-011 | Item labels | Could | Implemented | /items/{id}/label Code 128 SVG encoding item number only |
| FR-CTR-001 | Contract creation | Must | Implemented | services/contracts |
| FR-CTR-002 | Loan approval | Must | Implemented | services/contracts |
| FR-CTR-003 | Contract numbering | Must | Implemented | contract & ticket numbers at activation; renewal suffix -Rn (test_workflow3_renewal_e13) |
| FR-CTR-004 | Customer and item linkage | Must | Implemented | services/contracts |
| FR-CTR-005 | Contract terms | Must | Implemented | services/contracts |
| FR-CTR-006 | Maturity date | Must | Implemented | services/contracts |
| FR-CTR-007 | Fees and charges at origination | Must | Implemented | services/contracts |
| FR-CTR-008 | Activation and loan disbursement | Must | Implemented | contracts.activate (one transaction, idempotent, insufficient cash check); test_disbursement_rules, E2E 1 |
| FR-CTR-009 | Contract printing | Must | Implemented | documents/service.contract_docs (contract, ticket with barcode, loan receipt), reprint marked COPY |
| FR-CTR-010 | Contract status management | Must | Implemented | services/contracts |
| FR-CTR-011 | Contract amendments | Must | Implemented | services/amendments: CONTRACT_AMENDMENT approval (owner) for RATE_CHANGE and GRACE_CHANGE (new AMENDMENT term version after interest is settled to the effective date; M1/M2 before grace end only) and ITEM_CORRECTION (before/after kept). Cost increases refused unless `contract.amendment_cost_increase_permitted` (AC1); earlier versions read-only (AC2); audited (AC3). Payments posted before an applied amendment cannot be reversed. Fee waivers stay a separate FEE_WAIVER approval. tests/test_amendments.py |
| FR-CTR-012 | Contract history | Must | Implemented | contracts.timeline from audit; Contract → Timeline tab |
| FR-CTR-013 | Contract cancellation | Must | Implemented | services/contracts |
| FR-CALC-001 | Single calculation service | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-002 | Interest methods | Must | Implemented | calc/engine M1–M4, M5 as renewal capitalisation; tests E1–E9, E15, TST-015 |
| FR-CALC-003 | Fee calculation | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-004 | Overdue charges | Should | Implemented | engine.accrued_overdue (daily %, fixed per period, cap); E12, TST-011/013 |
| FR-CALC-005 | Day counting and minimum charge | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-006 | Rounding | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-007 | Maturity and grace dates | Must | Implemented | engine.maturity_date (days/months, end of month, following business day with holidays); E18, TST-018 |
| FR-CALC-008 | Partial repayment calculation | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-009 | Early repayment | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-010 | Outstanding balance and redemption quote | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-011 | Renewal calculation | Must | Implemented | calc/engine (tests/test_engine.py) |
| FR-CALC-012 | Recalculation after reversal | Must | Implemented | payments._exec_reversal restores interest_paid_to; test_workflow2 (TST-062: payoff 526.50 after reversal = E2+E12) |
| FR-CALC-013 | Policy versioning | Must | Implemented | loan_products versioned (code, version); contract_terms stores full parameter copy |
| FR-CALC-014 | Calculation explanation | Should | Implemented | calc/engine (tests/test_engine.py) |
| FR-PAY-001 | Record full repayment | Must | Implemented | services/payments |
| FR-PAY-002 | Record partial repayment | Must | Implemented | services/payments |
| FR-PAY-003 | Payment allocation | Must | Implemented | services/payments |
| FR-PAY-004 | Payment methods | Must | Implemented | services/payments |
| FR-PAY-005 | Receipts | Must | Implemented | services/payments |
| FR-PAY-006 | Payment history | Must | Implemented | services/payments |
| FR-PAY-007 | Duplicate request prevention | Must | Implemented | core/idempotency (replay, 422 reuse, 409 in progress); duplicate reference check; test_disbursement_rules, test_overpayment_and_duplicate_reference |
| FR-PAY-008 | Concurrency control on contract balances | Must | Implemented | SELECT … FOR UPDATE on contract/session/numbering in fixed order. TST-034 in `test_concurrency.py`: two counters paying at once are serialised (second payment allocated from the first one's interest-paid-to date), simultaneous redemptions post once, a parallel duplicate idempotency key posts once, a held contract lock makes the payment wait. Removing the contract lock makes the race tests fail. |
| FR-PAY-009 | Customer credit and refunds | Must | Implemented | refund request/approval/payout; credit available check (BR-REV-003); Repayments → Reversals & refunds |
| FR-PAY-010 | Authorised corrections | Must | Implemented | posted rows protected by DB triggers (test_immutability_triggers); corrections only by reversal/waiver/write-off |
| FR-PAY-011 | Payment reversal | Must | Implemented | services/payments |
| FR-PAY-012 | Outstanding balance recalculation | Must | Implemented | Balances always derived from ledger (no cached balance table). The daily integrity job also recomputes every cached contract field (interest_paid_to, overdue_charged_to, maturity and grace dates, renewal count) from term versions, posted payments and renewals and reports CACHE_MISMATCH. Every backend test ends with a clean integrity check; `test_integrity_recompute.py` corrupts each field and expects it reported. |
| FR-REN-001 | Identify eligible contracts | Must | Implemented | services/renewals |
| FR-REN-002 | Calculate renewal amount | Must | Implemented | services/renewals |
| FR-REN-003 | Record renewal payment | Must | Implemented | services/renewals |
| FR-REN-004 | Renewal approval | Should | Implemented | RENEWAL_EXCEPTION approval for over-max or post-grace renewals; test_renewal_after_grace_requires_approval |
| FR-REN-005 | Updated documents | Must | Implemented | services/renewals |
| FR-REN-006 | Preserve original terms and renewal history | Must | Implemented | services/renewals |
| FR-REN-007 | Re-appraisal on renewal | Could | Implemented | Renewal screen lists pledged items with a Re-appraise step; each re-appraisal is a new REAPPRAISAL record linked to the contract and business date — the intake appraisal and pledge value are never changed and the principal never increases (AC1). `renewal.reappraisal_required` (off by default) blocks renewal until every item is re-appraised in the current term; re-appraised collateral that breaks the loan-to-value limit makes the renewal need approval. `test_reappraisal.py`. |
| FR-RED-001 | Identify contract for redemption | Must | Implemented | services/redemption |
| FR-RED-002 | Calculate redemption amount | Must | Implemented | services/redemption |
| FR-RED-003 | Confirm payment completion | Must | Implemented | services/redemption |
| FR-RED-004 | Verify customer and authorisation | Must | Implemented | ticket match, identity check, representative rule, lost-ticket via approved exception; test_workflow4 |
| FR-RED-005 | Record release | Must | Implemented | services/redemption |
| FR-RED-006 | Redemption receipt | Must | Implemented | services/redemption |
| FR-RED-007 | Update custody records | Must | Implemented | services/redemption |
| FR-RED-008 | Exception release | Must | Implemented | EXCEPTION_RELEASE (owner), optional write-off posted as WRITE_OFF charges; flagged in RPT-10/RPT-16. Not covered by an automated test. |
| FR-RED-009 | Release reversal | Should | Implemented | same-day RELEASE_REVERSAL approval, correction movement. Not covered by an automated test. |
| FR-MAT-001 | Upcoming maturity list | Must | Implemented | services/collections |
| FR-MAT-002 | Daily status evaluation | Must | Implemented | collections.daily_evaluation idempotent per date (daily_evaluations unique), worker every 5 min, manual run; conditions derived. Missed-day backfill evaluates current date only. |
| FR-MAT-003 | Maturity notifications | Should | Implemented | In-app staff tasks; customer SMS/email reminders before and at maturity per the owner-approved `notify.customer_reminders` policy, only on contacts with consent — otherwise a staff call task (AC1); queued, sent by the worker and logged on Outgoing messages (test_reminders_go_only_to_consenting_customers_and_staff_get_a_task_otherwise) |
| FR-MAT-004 | Grace period handling | Must | Implemented | services/collections |
| FR-MAT-005 | Overdue tracking | Must | Implemented | services/collections |
| FR-MAT-006 | Approved overdue charges | Should | Implemented | services/collections |
| FR-MAT-007 | Customer contact log and notices | Must | Implemented | services/collections |
| FR-MAT-008 | Forfeiture eligibility review list | Must | Implemented | services/collections |
| FR-MAT-009 | Payment arrangement hold | Could | Implemented | PAYMENT_ARRANGEMENT approval sets arrangement_until; excluded from eligibility |
| FR-INV-001 | Intake into custody | Must | Implemented | services/items, services/forfeiture |
| FR-INV-002 | Items held in custody | Must | Implemented | services/items, services/forfeiture |
| FR-INV-003 | Item transfers | Must | Partial | Transfers between locations recorded with reason. Inter-site (branch) transfers with receiver confirmation not applicable in single-branch release. |
| FR-INV-004 | Physical inventory verification | Must | Implemented | stock counts (scan, submit, manager sign-off by another user, incidents for variances) |
| FR-INV-005 | Missing or damaged items | Must | Implemented | services/items, services/forfeiture |
| FR-INV-006 | Unredeemed items | Must | Implemented | services/items, services/forfeiture |
| FR-INV-007 | Forfeiture review and approval | Must | Implemented | forfeiture.open_review/_exec_forfeiture with eligibility re-check, legal reference, outstanding snapshot; test_workflow6 |
| FR-INV-008 | Disposal approval | Must | Implemented | services/items, services/forfeiture |
| FR-INV-009 | Item sale and disposal records | Must | Implemented | forfeiture.record_disposal (min price, proceeds via session, surplus/deficit snapshot, PENDING_POLICY flag); test_workflow6 |
| FR-INV-010 | Disposition traceability | Must | Implemented | services/items, services/forfeiture |
| FR-CSH-001 | Open cashier session | Must | Implemented | One open or pending session per cashier/drawer, denomination count. Float compared with the drawer's last accepted closing count (PREVIOUS_CLOSING) or a second user's count (`cash.opening_confirmation_required`); a difference above `cash.difference_tolerance`, or source OTHER (note required), puts the session in PENDING_OPENING until a manager approves (reject → CANCELLED). Cashier can cancel a pending opening. `test_opening_float.py`. |
| FR-CSH-002 | Opening balance | Must | Implemented | services/cash |
| FR-CSH-003 | Cash receipts | Must | Implemented | services/cash |
| FR-CSH-004 | Loan disbursements and cash disbursements | Must | Implemented | services/cash |
| FR-CSH-005 | Cash transfers | Should | Implemented | cash transfers with threshold approval and receiver ≠ sender confirmation; test_cash_transfer_dual_control |
| FR-CSH-006 | Operating expenses (optional) | Could | Implemented | Expenses paid from the cashier's own open session by approved category (`expense.categories`), receipt reference required (AC1); up to `expense.approval_threshold` they post at once, above it (or with no threshold) an EXPENSE approval by another user releases the cash; rejected/cancelled expenses move no cash; never beyond the drawer balance. EXPENSE cash purpose kept separate from loan and income; FIN-09 report and "operating expenses / result after expenses" in FIN-08. `test_expenses.py`. |
| FR-CSH-007 | Close session | Must | Implemented | close with count, expected formula, blind-count option; test_workflow5 |
| FR-CSH-008 | Cash differences and adjustment approval | Must | Implemented | CASH_DIFFERENCE approval above tolerance, OVER_SHORT movement; test_workflow5 |
| FR-CSH-009 | Reconciliation reports | Must | Implemented | services/cash |
| FR-CSH-010 | Session reopening control | Must | Implemented | closed sessions reject movements; SESSION_REOPEN owner approval |
| FR-FIN-001 | Outstanding principal report | Must | Implemented | reports/catalogue |
| FR-FIN-002 | Disbursement and repayment reports | Must | Implemented | reports/catalogue |
| FR-FIN-003 | Income report | Must | Implemented | reports/catalogue |
| FR-FIN-004 | Refunds and reversals report | Must | Implemented | reports/catalogue |
| FR-FIN-005 | Daily transaction summary | Must | Implemented | reports/catalogue |
| FR-FIN-006 | Disposal results | Must | Implemented | reports/catalogue |
| FR-FIN-007 | Financial reconciliation | Must | Implemented | reports FIN-07 principal reconciliation; test_reports_and_dashboard (difference 0) |
| FR-FIN-008 | Profit and loss summary (operational) | Should | Implemented | reports FIN-08 labelled 'Operational, not statutory' (no expenses, FR-CSH-006 not used) |
| FR-FIN-009 | Excel exports | Must | Implemented | reports/catalogue |
| FR-FIN-010 | Full accounting (future) | Won’t | Won't (SRS) | Full accounting out of scope (AS-07). |
| FR-RPT-001 | Report catalogue | Must | Implemented | reports/* |
| FR-RPT-002 | Filters, sorting, pagination | Must | Implemented | Filters per report and required-filter validation. Report runs take `sort` (any report column; numbers sort numerically, empty values last), `order`, `page`, `page_size` (1–1000, default 100); `row_count` and totals cover the whole result; Excel/PDF exports contain every row in the chosen order. Report screen sorts by column header and pages. `test_report_paging.py`. |
| FR-RPT-003 | PDF output | Must | Implemented | reports/export.to_pdf with header, filters, generation time/user, page numbers |
| FR-RPT-004 | Excel output | Must | Implemented | reports/export.to_xlsx numeric cells + Parameters sheet; test_reports_and_dashboard |
| FR-RPT-005 | Dashboard | Must | Implemented | reports/dashboard.build role-based indicators with definitions and as-of; values from report functions |
| FR-RPT-006 | Export audit | Must | Implemented | report.export / report.view audit entries with filters and row count |
| FR-RPT-007 | Background generation | Should | Implemented | `POST /reports/{code}/exports` queues a REPORT_EXPORT job; the worker runs it as the requesting user (permissions and active status re-checked), stores the file privately and notifies the user; only the requester can download. Files expire after `report.export_retention_hours` (default 24, AC1) and are then deleted by the worker. Direct Excel/PDF exports above `report.sync_export_max_rows` (default 5,000) are refused with an offer to run them in the background. Report screen: Background export button and My exports panel. `test_report_exports.py`. |
| FR-DOC-001 | Template management | Must | Implemented | Versioned templates per type/language on a fixed system layout (no HTML or template code accepted, AC1); owner legal text printed escaped and marked "Owner-supplied terms · version" (AC2); `{{placeholder}}` fields from a fixed list (unknown ones refused, values escaped); PNG/JPEG logo per draft version by its author; specimen preview (HTML in a sandboxed frame, PDF) of any version, never numbered or registered; activation by another user. `test_templates.py`. |
| FR-DOC-002 | Pawn contract and pawn ticket | Must | Implemented | documents/* |
| FR-DOC-003 | Repayment receipts | Must | Implemented | documents/* |
| FR-DOC-004 | Renewal agreements | Must | Implemented | documents/* |
| FR-DOC-005 | Redemption receipts | Must | Implemented | documents/* |
| FR-DOC-006 | Customer notices | Must | Implemented | notices generated (PDF via worker), delivery recorded; required for forfeiture |
| FR-DOC-007 | Document register | Must | Implemented | document_records with checksum, template version, snapshot; immutable (trigger) |
| FR-DOC-008 | In-application notifications | Must | Implemented | documents/* |
| FR-DOC-009 | Optional email/SMS | Could | Implemented | Outbox table + worker delivery with retries; SMTP (STARTTLS/SSL) and SMS webhook adapters, file adapter for demos; "Email" action on the document register sends the PDF to a consenting email contact; log page with retry (test_messaging.py) |
| FR-DOC-010 | Khmer and Unicode support | Must | Implemented | UTF-8, Khmer name fields, Noto Sans Khmer. Interface fully in Khmer (~1,700 strings in `lib/locales/km.json`; every screen crawled in Khmer), server messages, explanations, setting/permission descriptions and report names translated by pattern (`km-server.json`, ~870 templates); documents follow the customer's preferred language with seeded Khmer templates and Khmer headings/labels (test_khmer_documents.py). Language saved per user and browser |
| FR-CFG-001 | Loan products and interest configuration | Must | Implemented | products service: all parameters mandatory, validation, enabled methods, max rates, owner approval; Settings → Loan products |
| FR-CFG-002 | Fee configuration | Must | Implemented | services/settings, services/products |
| FR-CFG-003 | Item categories and appraisal checklists | Must | Implemented | services/settings, services/products |
| FR-CFG-004 | Loan terms and calendar | Must | Implemented | services/settings, services/products |
| FR-CFG-005 | Approval thresholds | Must | Implemented | Thresholds and amount bands configurable and versioned (policy approval). Number of approvers per request type, currency and amount band via `approval.multi_approver_rules`; fixed on the request when raised; each approval an immutable `approval_decisions` row by a different eligible user; any rejection ends the request. `test_multi_approver.py`. |
| FR-CFG-006 | Numbering | Must | Implemented | numbering.patterns technical setting; test_numbering_pattern_setting |
| FR-CFG-007 | Business settings | Must | Implemented | Branch profile (English/Khmer name, address, phone) edited by owner or technical administrator with a reason, audited before/after, printed on documents generated afterwards (`/branch-profile`, Settings → Branch profile). Currencies, payment methods, time zone, required fields, ID types, tolerance via validated settings. Business-date cut-off `business.date_cutoff` (HH:MM, 12:00 or later; unset by default as in the SRS): postings at or after it count for the next business date. `test_business_settings.py`. |
| FR-CFG-008 | Document templates | Must | Implemented | services/settings, services/products |
| FR-CFG-009 | User roles | Must | Implemented | services/settings, services/products |
| FR-CFG-010 | Policy change approval | Must | Implemented | POLICY_CHANGE approval for products and policy settings, drafter ≠ approver; test_policy_change_requires_owner_approval |
| FR-CFG-011 | Forfeiture and disposal policy settings | Must | Implemented | forfeiture.policy and disposal settings; forfeiture disabled until approved (test_workflow6) |
| FR-CFG-012 | Audit records | Must | Implemented | core/audit in the same transaction; DB triggers make audit_logs append-only (test_immutability_triggers) instead of role privileges |
| FR-CFG-013 | Audit review | Must | Implemented | /audit-logs search, CSV export (audited), RPT-16 exceptions |

## Non-functional requirements (selected)

| ID | Status | Evidence / gap |
|---|---|---|
| NFR-SEC-002 | Implemented | deny-by-default `require()` on all routes; route-mapping test; role × route matrix test (`test_permission_matrix.py`) |
| NFR-SEC-003 | Implemented | Argon2id hashes |
| NFR-SEC-004 | Implemented | HttpOnly/SameSite cookies, Secure via SECURE_COOKIES, CSRF header |
| NFR-SEC-005 | Implemented | Optional built-in TLS front door (`--profile tls`, `frontend/tls-proxy.mjs`): TLS 1.2+ only, modern ciphers, HSTS, HTTP→HTTPS redirect; verified TLS 1.1 refused, TLS 1.2/1.3 accepted. Database stays on the internal Docker network (not published) |
| NFR-SEC-006 | Implemented | ID numbers and MFA secrets encrypted (Fernet, key outside DB); backups AES-256-GCM encrypted (`app.backup_crypto`, test_backup_crypto.py). Disk/volume encryption of the host remains a hosting setting (BitLocker/LUKS), see SECURITY.md |
| NFR-SEC-007 | Implemented | Pydantic strict models (extra=forbid), decimal strings, float rejected; test_unknown_fields_rejected |
| NFR-SEC-009 | Implemented | Login rate limit per IP+user and per IP; general API limit `API_RATE_PER_MINUTE` (default 300/min) per signed-in session or per IP when signed out, 429 with Retry-After, health checks exempt (`test_rate_limit.py`) |
| NFR-SEC-011 | Implemented | upload size limit, magic-byte type check, random storage keys, authorised download only |
| NFR-SEC-013 | Implemented | docs disabled in production (EXPOSE_DOCS), security headers, non-root containers, API not published |
| NFR-FIN-001/002 | Implemented | Decimal only; E1–E18 unit tests; property-based invariants (TST-019, `test_engine_properties.py`) |
| NFR-INT-003 | Implemented | immutability triggers on ledger, movements, audit, terms, documents |
| NFR-INT-004 | Implemented | daily integrity check (allocations vs payments, negative balances, redeemed with balance, cached-field recomputation); `python -m app.integrity`; run after every backend test |
| NFR-REL-001 | Implemented | documents generated via outbox jobs; failures retried, never roll back postings |
| NFR-MNT-003 | Implemented | `pytest --cov=app`: 75% of backend statements overall; calculation engine 86%, ledger 100%, idempotency 97%; lowest is PDF document generation (34%, WeasyPrint only in the container) — see TESTING.md |
| NFR-PERF-001…006 | Implemented | `perf/loadtest.py`, 20 concurrent users, 90 s mixed workload, 0 errors: reads/saves p95 406 ms (≤500), search p95 281 ms (≤1 s), postings p95 1.08 s (≤1.5 s), reports ≤1,000 rows p95 3.6 s (≤5 s), dashboard p95 719 ms (≤2 s, after removing N+1 queries). Daily evaluation with the ledger integrity check measured on 20,000 active contracts: 11.1 s (≤10 min; test_batch_scale.py). PDFs 0.2–0.7 s (≤3 s). Developer laptop, 2 API workers; repeat on the production server |
| NFR-BKP-001…006 | Partial | pg_dump + file archive scripts, now encrypted (AES-256-GCM) when a backup key is set; restore decrypts; restore drill verified into a scratch DB. WAL archiving/PITR and the off-site copy are hosting tasks (BACKUP_RESTORE.md) |
| NFR-PRIV-004 | Implemented | `privacy.retention` policy (owner-approved; off until configured, OQ-18); preview, then a DATA_RETENTION request executed only on owner approval: eligible customers (all contracts closed, no credit, no activity for N years) anonymised — names, profile, contacts, ID numbers, photos/documents (files deleted); message text cleared; financial, custody, audit records and issued documents kept; audited without personal data (test_retention.py) |
| NFR-ACC-002 | Implemented | axe-core WCAG 2.1 A/AA scan of 26 screens across six roles plus sign-in: 0 violations after fixes (menu heading contrast, accessible names containing visible text, filter buttons instead of panel-less tabs, keyboard-reachable scrolling tables); labelled controls, keyboard navigation |
