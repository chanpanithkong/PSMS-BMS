# Requirements traceability

Source: PSMS-SRS-001 v0.9. Acceptance is pending unless backed by a recorded execution. Source test IDs are specifications, not execution results.

| ID | Source description | SRS tests on matching row | Acceptance |
|---|---|---|---|
| BR-AUD-001 | All events listed in FR-CFG-012 are |  | Pending verification |
| BR-AUT-001 | Users cannot grant roles or |  | Pending verification |
| BR-AUT-002 | An approval must be given by a |  | Pending verification |
| BR-AUT-003 | The cashier who posts a redemption |  | Pending verification |
| BR-CSH-001 | One open session per cashier and |  | Pending verification |
| BR-CSH-002 | Expected closing = opening + cash in |  | Pending verification |
| BR-CSH-003 | Cash transfers require sender and |  | Pending verification |
| BR-CSH-004 | Closed sessions cannot be edited; |  | Pending verification |
| BR-CTR-001 | Contract, ticket, receipt and other |  | Pending verification |
| BR-CTR-002 | A contract with a posted |  | Pending verification |
| BR-CTR-003 | Contract terms are immutable once |  | Pending verification |
| BR-CUS-001 | Mandatory customer data fields and |  | Pending verification |
| BR-CUS-002 | A contract may be activated only for Prevents lending to |  | Pending verification |
| BR-CUS-003 | Blocked customers cannot receive |  | Pending verification |
| BR-CUS-004 | Identification numbers are unique |  | Pending verification |
| BR-DSP-001 | Only Forfeited items with an |  | Pending verification |
| BR-DSP-002 | Disposal proceeds are recorded |  | Pending verification |
| BR-ELG-001 | A customer is eligible for a new |  | Pending verification |
| BR-ELG-002 | Principal must be within the product |  | Pending verification |
| BR-ELG-003 | Loans above the user’s approval |  | Pending verification |
| BR-FEE-001 | Fees are charged only if defined in |  | Pending verification |
| BR-FOR-001 | An overdue contract is never |  | Pending verification |
| BR-FOR-002 | Required customer notices must be |  | Pending verification |
| BR-FOR-003 | A payment received after forfeiture |  | Pending verification |
| BR-INT-001 | Only interest methods, rates and |  | Pending verification |
| BR-INT-002 | Days are counted end-exclusive |  | Pending verification |
| BR-INT-003 | Each posted charge is rounded once |  | Pending verification |
| BR-INT-004 | Interest is never charged on interest |  | Pending verification |
| BR-ITM-001 | Each item has a category, |  | Pending verification |
| BR-ITM-002 | A serial number already recorded on Detect duplicates |  | Pending verification |
| BR-ITM-003 | Minimum intake photographs per |  | Pending verification |
| BR-ITM-004 | An item may belong to only one |  | Pending verification |
| BR-ITM-005 | Custody movements are append- |  | Pending verification |
| BR-ITM-006 | Items with an open |  | Pending verification |
| BR-MAT-001 | Maturity date = start date + term |  | Pending verification |
| BR-OVD-001 | Grace period = configured days after |  | Pending verification |
| BR-OVD-002 | Overdue charges apply only if an |  | Pending verification |
| BR-PAY-001 | Payments are allocated in the |  | Pending verification |
| BR-PAY-002 | Partial payments settle charges to |  | Pending verification |
| BR-PAY-003 | Payment amounts must be positive |  | Pending verification |
| BR-PAY-004 | Payments exceeding the payoff are |  | Pending verification |
| BR-PAY-005 | Each financial request is processed |  | Pending verification |
| BR-RDM-002 | See SRS |  | Pending verification |
| BR-REL-001 | Items may be released only when |  | Pending verification |
| BR-REL-002 | Release requires ticket presentation |  | Pending verification |
| BR-REL-003 | Exception releases require OWNER |  | Pending verification |
| BR-REN-001 | A contract is renewable if Active, |  | Pending verification |
| BR-REN-002 | Renewal requires payment of the |  | Pending verification |
| BR-REV-001 | Posted financial transactions are |  | Pending verification |
| BR-REV-002 | Reversals require approval by a user |  | Pending verification |
| BR-REV-003 | Refunds cannot exceed the |  | Pending verification |
| FR-AUTH-001 | Login | TST-101 | Pending verification |
| FR-AUTH-002 | Logout | TST-102 | Pending verification |
| FR-AUTH-003 | User management | TST-103 | Pending verification |
| FR-AUTH-004 | Password reset | TST-104 | Pending verification |
| FR-AUTH-005 | Role-based access control | TST-070 | Pending verification |
| FR-AUTH-006 | Permission management | TST-105 | Pending verification |
| FR-AUTH-007 | Session security | TST-078 | Pending verification |
| FR-AUTH-008 | Login throttling and lockout | TST-079 | Pending verification |
| FR-AUTH-009 | Password policy | TST-106 | Pending verification |
| FR-AUTH-010 | Multi-factor authentication | TST-107 | Pending verification |
| FR-AUTH-011 | Branch-level access | TST-074 | Pending verification |
| FR-AUTH-012 | Transaction approval workflow | TST-076 | Pending verification |
| FR-AUTH-013 | Audit logging of access events | TST-108 | Pending verification |
| FR-CALC-001 | Single calculation service | TST-020 | Pending verification |
| FR-CALC-002 | Interest methods | TST-001 | Pending verification |
| FR-CALC-003 | Fee calculation | TST-141 | Pending verification |
| FR-CALC-004 | Overdue charges | TST-011 | Pending verification |
| FR-CALC-005 | Day counting and minimum charge | TST-006 | Pending verification |
| FR-CALC-006 | Rounding | TST-014, TST-016 | Pending verification |
| FR-CALC-007 | Maturity and grace dates | TST-010 | Pending verification |
| FR-CALC-008 | Partial repayment calculation | TST-021 | Pending verification |
| FR-CALC-009 | Early repayment | TST-004, TST-005 | Pending verification |
| FR-CALC-010 | Outstanding balance and redemption quote | TST-042 | Pending verification |
| FR-CALC-011 | Renewal calculation | TST-025 | Pending verification |
| FR-CALC-012 | Recalculation after reversal | TST-062 | Pending verification |
| FR-CALC-013 | Policy versioning | TST-142 | Pending verification |
| FR-CALC-014 | Calculation explanation | TST-143 | Pending verification |
| FR-CFG-001 | Loan products and interest configuration | TST-200 | Pending verification |
| FR-CFG-002 | Fee configuration | TST-201 | Pending verification |
| FR-CFG-003 | Item categories and appraisal checklists | TST-202 | Pending verification |
| FR-CFG-004 | Loan terms and calendar | TST-203 | Pending verification |
| FR-CFG-005 | Approval thresholds | TST-204 | Pending verification |
| FR-CFG-006 | Numbering | TST-205 | Pending verification |
| FR-CFG-007 | Business settings | TST-206 | Pending verification |
| FR-CFG-008 | Document templates | TST-207 | Pending verification |
| FR-CFG-009 | User roles | TST-208 | Pending verification |
| FR-CFG-010 | Policy change approval | TST-209 | Pending verification |
| FR-CFG-011 | Forfeiture and disposal policy settings | TST-210 | Pending verification |
| FR-CFG-012 | Audit records | TST-066, TST-067 | Pending verification |
| FR-CFG-013 | Audit review | TST-211 | Pending verification |
| FR-CSH-001 | Open cashier session | TST-174 | Pending verification |
| FR-CSH-002 | Opening balance | TST-175 | Pending verification |
| FR-CSH-003 | Cash receipts | TST-176 | Pending verification |
| FR-CSH-004 | Loan disbursements and cash disbursements | TST-080 | Pending verification |
| FR-CSH-005 | Cash transfers | TST-177 | Pending verification |
| FR-CSH-006 | Operating expenses (optional) | TST-178 | Pending verification |
| FR-CSH-007 | Close session | TST-055 | Pending verification |
| FR-CSH-008 | Cash differences and adjustment approval | TST-056, TST-057 | Pending verification |
| FR-CSH-009 | Reconciliation reports | TST-059 | Pending verification |
| FR-CSH-010 | Session reopening control | TST-179 | Pending verification |
| FR-CTR-001 | Contract creation | TST-131 | Pending verification |
| FR-CTR-002 | Loan approval | TST-132 | Pending verification |
| FR-CTR-003 | Contract numbering | TST-082 | Pending verification |
| FR-CTR-004 | Customer and item linkage | TST-133 | Pending verification |
| FR-CTR-005 | Contract terms | TST-134 | Pending verification |
| FR-CTR-006 | Maturity date | TST-135 | Pending verification |
| FR-CTR-007 | Fees and charges at origination | TST-136 | Pending verification |
| FR-CTR-008 | Activation and loan disbursement | TST-081 | Pending verification |
| FR-CTR-009 | Contract printing | TST-096 | Pending verification |
| FR-CTR-010 | Contract status management | TST-137 | Pending verification |
| FR-CTR-011 | Contract amendments | TST-138 | Pending verification |
| FR-CTR-012 | Contract history | TST-139 | Pending verification |
| FR-CTR-013 | Contract cancellation | TST-140 | Pending verification |
| FR-CUS-001 | Customer registration | TST-109 | Pending verification |
| FR-CUS-002 | Unique customer number | TST-110 | Pending verification |
| FR-CUS-003 | Contact information | TST-111 | Pending verification |
| FR-CUS-004 | Identification information | TST-112 | Pending verification |
| FR-CUS-005 | Duplicate detection | TST-113 | Pending verification |
| FR-CUS-006 | Customer search | TST-114 | Pending verification |
| FR-CUS-007 | Customer profile and transaction history | TST-115 | Pending verification |
| FR-CUS-008 | Active contracts and outstanding balances | TST-116 | Pending verification |
| FR-CUS-009 | Customer documents | TST-117 | Pending verification |
| FR-CUS-010 | Customer photograph | TST-118 | Pending verification |
| FR-CUS-011 | Privacy and access restrictions | TST-073 | Pending verification |
| FR-CUS-012 | Customer status and restrictions | TST-119 | Pending verification |
| FR-DOC-001 | Template management | TST-192 | Pending verification |
| FR-DOC-002 | Pawn contract and pawn ticket | TST-193 | Pending verification |
| FR-DOC-003 | Repayment receipts | TST-194 | Pending verification |
| FR-DOC-004 | Renewal agreements | TST-195 | Pending verification |
| FR-DOC-005 | Redemption receipts | TST-196 | Pending verification |
| FR-DOC-006 | Customer notices | TST-197 | Pending verification |
| FR-DOC-007 | Document register | TST-096 | Pending verification |
| FR-DOC-008 | In-application notifications | TST-198 | Pending verification |
| FR-DOC-009 | Optional email/SMS | TST-199 | Pending verification |
| FR-DOC-010 | Khmer and Unicode support | TST-095 | Pending verification |
| FR-FIN-001 | Outstanding principal report | TST-180 | Pending verification |
| FR-FIN-002 | Disbursement and repayment reports | TST-181 | Pending verification |
| FR-FIN-003 | Income report | TST-091 | Pending verification |
| FR-FIN-004 | Refunds and reversals report | TST-182 | Pending verification |
| FR-FIN-005 | Daily transaction summary | TST-092 | Pending verification |
| FR-FIN-006 | Disposal results | TST-183 | Pending verification |
| FR-FIN-007 | Financial reconciliation | TST-064 | Pending verification |
| FR-FIN-008 | Profit and loss summary (operational) | TST-184 | Pending verification |
| FR-FIN-009 | Excel exports | TST-185 | Pending verification |
| FR-FIN-010 | Full accounting (future) | TST-186 | Pending verification |
| FR-INV-001 | Intake into custody | TST-165 | Pending verification |
| FR-INV-002 | Items held in custody | TST-166 | Pending verification |
| FR-INV-003 | Item transfers | TST-167 | Pending verification |
| FR-INV-004 | Physical inventory verification | TST-168 | Pending verification |
| FR-INV-005 | Missing or damaged items | TST-169 | Pending verification |
| FR-INV-006 | Unredeemed items | TST-170 | Pending verification |
| FR-INV-007 | Forfeiture review and approval | TST-052, TST-054 | Pending verification |
| FR-INV-008 | Disposal approval | TST-171 | Pending verification |
| FR-INV-009 | Item sale and disposal records | TST-172 | Pending verification |
| FR-INV-010 | Disposition traceability | TST-173 | Pending verification |
| FR-ITM-001 | Item registration | TST-120 | Pending verification |
| FR-ITM-002 | Item categories | TST-121 | Pending verification |
| FR-ITM-003 | Serial numbers and identifying characteristics | TST-122 | Pending verification |
| FR-ITM-004 | Condition assessment | TST-123 | Pending verification |
| FR-ITM-005 | Photographs | TST-124 | Pending verification |
| FR-ITM-006 | Estimated market value | TST-125 | Pending verification |
| FR-ITM-007 | Assessed collateral value | TST-126 | Pending verification |
| FR-ITM-008 | Storage location | TST-127 | Pending verification |
| FR-ITM-009 | Item movement history | TST-128 | Pending verification |
| FR-ITM-010 | Item status management | TST-129 | Pending verification |
| FR-ITM-011 | Item labels | TST-130 | Pending verification |
| FR-MAT-001 | Upcoming maturity list | TST-157 | Pending verification |
| FR-MAT-002 | Daily status evaluation | TST-050 | Pending verification |
| FR-MAT-003 | Maturity notifications | TST-158 | Pending verification |
| FR-MAT-004 | Grace period handling | TST-159 | Pending verification |
| FR-MAT-005 | Overdue tracking | TST-160 | Pending verification |
| FR-MAT-006 | Approved overdue charges | TST-161 | Pending verification |
| FR-MAT-007 | Customer contact log and notices | TST-162 | Pending verification |
| FR-MAT-008 | Forfeiture eligibility review list | TST-163 | Pending verification |
| FR-MAT-009 | Payment arrangement hold | TST-164 | Pending verification |
| FR-PAY-001 | Record full repayment | TST-026, TST-027 | Pending verification |
| FR-PAY-002 | Record partial repayment | TST-021, TST-023 | Pending verification |
| FR-PAY-003 | Payment allocation | TST-031 | Pending verification |
| FR-PAY-004 | Payment methods | TST-144 | Pending verification |
| FR-PAY-005 | Receipts | TST-094 | Pending verification |
| FR-PAY-006 | Payment history | TST-145 | Pending verification |
| FR-PAY-007 | Duplicate request prevention | TST-033, TST-035 | Pending verification |
| FR-PAY-008 | Concurrency control on contract balances | TST-034 | Pending verification |
| FR-PAY-009 | Customer credit and refunds | TST-146 | Pending verification |
| FR-PAY-010 | Authorised corrections | TST-065 | Pending verification |
| FR-PAY-011 | or redeemed. | TST-061 | Pending verification |
| FR-PAY-012 | Outstanding balance recalculation | TST-147 | Pending verification |
| FR-RED-001 | Identify contract for redemption | TST-044 | Pending verification |
| FR-RED-002 | Calculate redemption amount | TST-152 | Pending verification |
| FR-RED-003 | Confirm payment completion | TST-045 | Pending verification |
| FR-RED-004 | Verify customer and authorisation | TST-153 | Pending verification |
| FR-RED-005 | Record release | TST-043 | Pending verification |
| FR-RED-006 | Redemption receipt | TST-154 | Pending verification |
| FR-RED-007 | Update custody records | TST-155 | Pending verification |
| FR-RED-008 | Exception release | TST-048 | Pending verification |
| FR-RED-009 | Release reversal | TST-156 | Pending verification |
| FR-REN-001 | Identify eligible contracts | TST-148 | Pending verification |
| FR-REN-002 | Calculate renewal amount | TST-149 | Pending verification |
| FR-REN-003 | Record renewal payment | TST-036, TST-037 | Pending verification |
| FR-REN-004 | Renewal approval | TST-040 | Pending verification |
| FR-REN-005 | Updated documents | TST-150 | Pending verification |
| FR-REN-006 | Preserve original terms and renewal history | TST-041 | Pending verification |
| FR-REN-007 | Re-appraisal on renewal | TST-151 | Pending verification |
| FR-RPT-001 | Report catalogue | TST-187 | Pending verification |
| FR-RPT-002 | Filters, sorting, pagination | TST-188 | Pending verification |
| FR-RPT-003 | PDF output | TST-189 | Pending verification |
| FR-RPT-004 | Excel output | TST-190 | Pending verification |
| FR-RPT-005 | Dashboard | TST-090 | Pending verification |
| FR-RPT-006 | Export audit | TST-093 | Pending verification |
| FR-RPT-007 | Background generation | TST-191 | Pending verification |
| NFR-ACC-001 | Keyboard operability of all counter | TST-362 | Pending verification |
| NFR-ACC-002 | Labels and accessible names for all | TST-363 | Pending verification |
| NFR-ACC-003 | Contrast ≥ 4.5:1; status not conveyed | TST-364 | Pending verification |
| NFR-ACC-004 | Error messages announced to assistive | TST-365 | Pending verification |
| NFR-AUD-001 | All events in FR-CFG-012 audited with | TST-067 | Pending verification |
| NFR-AUD-002 | Audit log append-only for the | TST-066 | Pending verification |
| NFR-AUD-003 | Audit search for one contract over 5 | TST-357 | Pending verification |
| NFR-AUD-004 | Server clocks synchronised via NTP (±1 | TST-358 | Pending verification |
| NFR-AVL-001 | Proposed availability 99.5 % during | TST-325 | Pending verification |
| NFR-AVL-002 | Planned maintenance outside business | TST-326 | Pending verification |
| NFR-AVL-003 | Documented manual fallback | TST-327 | Pending verification |
| NFR-BKP-001 | Daily full database backup plus | TST-343 | Pending verification |
| NFR-BKP-002 | Daily backup of document/photo | TST-344 | Pending verification |
| NFR-BKP-003 | Backups encrypted; at least one copy | TST-345 | Pending verification |
| NFR-BKP-004 | Proposed RPO 15 minutes (with WAL | TST-097 | Pending verification |
| NFR-BKP-005 | Proposed RTO 4 business hours. | TST-097 | Pending verification |
| NFR-BKP-006 | Quarterly restore test to isolated | TST-097 | Pending verification |
| NFR-BKP-007 | Retention: daily 30 days, monthly 12 | TST-346 | Pending verification |
| NFR-CMP-001 | Supports current and previous major | TST-347 | Pending verification |
| NFR-CMP-002 | PDFs print correctly on A4/A5 and, if | TST-348 | Pending verification |
| NFR-CMP-003 | Excel exports open in Excel 2016+ and | TST-349 | Pending verification |
| NFR-CMP-004 | UTF-8 storage; NFC normalisation; | TST-350 | Pending verification |
| NFR-CMP-005 | Barcode scanners operating as | TST-351 | Pending verification |
| NFR-CON-001 | Each financial operation executes in | TST-034 | Pending verification |
| NFR-CON-002 | Idempotency keys stored with request | TST-033 | Pending verification |
| NFR-CON-003 | Optimistic locking (row_version) on | TST-360 | Pending verification |
| NFR-CON-004 | Transactions use READ COMMITTED | TST-361 | Pending verification |
| NFR-FIN-001 | Exact decimal arithmetic throughout | TST-019 | Pending verification |
| NFR-FIN-002 | All illustrative examples E1–E18 | TST-019 | Pending verification |
| NFR-FIN-003 | Identical results across API, screens, | TST-020 | Pending verification |
| NFR-FIN-004 | Principal and cash reconciliations (FR- | TST-059 | Pending verification |
| NFR-FIN-005 | Calculation engine results reviewed and Sign-off record | TST-359 | Pending verification |
| NFR-INT-001 | Business numbers protected by unique | TST-339 | Pending verification |
| NFR-INT-002 | CHECK constraints for positive | TST-340 | Pending verification |
| NFR-INT-003 | Posted financial and custody records | TST-341 | Pending verification |
| NFR-INT-004 | Daily integrity job recomputes contract | TST-342 | Pending verification |
| NFR-MNT-001 | Modular backend (routers, schemas, | TST-333 | Pending verification |
| NFR-MNT-002 | Linting/formatting (Ruff, Black, ESLint, | TST-334 | Pending verification |
| NFR-MNT-003 | Test coverage ≥ 80 % backend overall | TST-335 | Pending verification |
| NFR-MNT-004 | All schema changes via reviewed | TST-336 | Pending verification |
| NFR-MNT-005 | OpenAPI documentation with examples Review | TST-337 | Pending verification |
| NFR-MNT-006 | Structured JSON logs with request ID, | TST-338 | Pending verification |
| NFR-PERF-001 | Standard API requests (single record | TST-301 | Pending verification |
| NFR-PERF-002 | Customer/contract search (number, | TST-302 | Pending verification |
| NFR-PERF-003 | Payment, renewal and redemption | TST-303 | Pending verification |
| NFR-PERF-004 | Receipt and ticket PDF generation | TST-304 | Pending verification |
| NFR-PERF-005 | Dashboard loads within 2 s at p95. | TST-305 | Pending verification |
| NFR-PERF-006 | Daily maturity/overdue evaluation | TST-306 | Pending verification |
| NFR-PRIV-001 | Data minimisation: only configured | TST-321 | Pending verification |
| NFR-PRIV-002 | ID numbers masked by default; full | TST-068 | Pending verification |
| NFR-PRIV-003 | Customer data exports limited to | TST-322 | Pending verification |
| NFR-PRIV-004 | Retention periods configurable per | TST-323 | Pending verification |
| NFR-PRIV-005 | Non-production environments use | TST-324 | Pending verification |
| NFR-REL-001 | Failures in notifications, PDF generation | TST-037 | Pending verification |
| NFR-REL-002 | Users see clear errors with a reference | TST-328 | Pending verification |
| NFR-REL-003 | Services restart automatically; | TST-329 | Pending verification |
| NFR-REL-004 | Daily scheduled jobs are idempotent | TST-050 | Pending verification |
| NFR-SCL-001 | Meets performance targets with 10 | TST-330 | Pending verification |
| NFR-SCL-002 | Stateless API instances can be added | TST-331 | Pending verification |
| NFR-SCL-003 | Branch-ready schema (branch_id) | TST-332 | Pending verification |
| NFR-SEC-001 | Authentication per FR-AUTH-001 to | TST-307 | Pending verification |
| NFR-SEC-002 | Server-side, deny-by-default | TST-308 | Pending verification |
| NFR-SEC-003 | Passwords hashed with Argon2id (or | TST-309 | Pending verification |
| NFR-SEC-004 | Session cookies HttpOnly, Secure, | TST-310 | Pending verification |
| NFR-SEC-005 | TLS 1.2+ for all traffic with HSTS; | TST-311 | Pending verification |
| NFR-SEC-006 | Encryption at rest for database | TST-312 | Pending verification |
| NFR-SEC-007 | All inputs validated by Pydantic (types, | TST-313 | Pending verification |
| NFR-SEC-008 | Parameterised queries only; output | TST-314 | Pending verification |
| NFR-SEC-009 | Rate limiting: login (proposed | TST-315 | Pending verification |
| NFR-SEC-010 | Secrets supplied via secret store or | TST-316 | Pending verification |
| NFR-SEC-011 | File uploads restricted by allow-list and | TST-317 | Pending verification |
| NFR-SEC-012 | Dependency scanning (pip-audit, npm | TST-318 | Pending verification |
| NFR-SEC-013 | Secure configuration: debug off in | TST-319 | Pending verification |
| NFR-SEC-014 | Independent security review or | TST-320 | Pending verification |
| NFR-USA-001 | A trained cashier records a partial | TST-352 | Pending verification |
| NFR-USA-002 | A trained loan officer creates a single- | TST-353 | Pending verification |
| NFR-USA-003 | Every financial confirmation dialog | TST-354 | Pending verification |
| NFR-USA-004 | Field-level validation messages in the | TST-355 | Pending verification |
| NFR-USA-005 | Responsive layout usable from 1024 px | TST-356 | Pending verification |
