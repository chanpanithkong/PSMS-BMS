# Security

No compliance with any standard is claimed (SRS CN-07). Reference: OWASP ASVS concepts.

## Authentication
* Username + password; Argon2id hashes; minimum 12 characters and a bundled deny-list; username may not appear in the password.
* Temporary passwords (new users, admin reset) must be changed before any other API call (`PASSWORD_CHANGE_REQUIRED`).
* Lockout after 5 consecutive failures for 15 minutes; rate limit of 10 attempts/min per IP+username and 60/min per IP.
* General API rate limit: `API_RATE_PER_MINUTE` requests per minute (default 300) per signed-in session, or per client IP when signed out; over the limit the API answers 429 with `Retry-After`. In-process per API worker. 0 disables it.
* Two-step sign-in setup shows a QR code (generated server-side with `segno`) as well as the typed key.
* Server-side sessions: random 256-bit token in an HttpOnly, SameSite=Lax cookie (Secure when `SECURE_COOKIES=true`); only the SHA-256 is stored. Idle timeout 15 min, absolute 10 h. Logout, password change, deactivation and role/permission reduction revoke sessions. Users can end their own other sessions and administrators can end any session or sign a user out everywhere (Active sessions page, audited).
* Two-step sign-in (FR-AUTH-010): TOTP secret encrypted with the field-encryption key; recovery codes stored as keyed hashes; `auth.mfa_required_roles` makes it mandatory per role. The password step alone never creates a session for an MFA user.
* Design deviation from FR-AUTH-007 (access/refresh token rotation): opaque server-side sessions are used instead. Every request is checked against the session row, so revocation, idle timeout and permission changes take effect on the next request, and there is no bearer token that stays valid after revocation.
* CSRF: double-submit token (`psms_csrf` cookie + `X-CSRF-Token` header) on every state-changing request.
* Generic error for unknown user / wrong password; constant-time dummy hash for unknown users.
* **Not implemented:** MFA (FR-AUTH-010), self-service email reset, refresh-token rotation.

## Authorisation
* Deny by default: every route declares `require(...)` or `authenticated`; a test fails on any unmapped route.
* 75 permissions: SRS Appendix A plus three additions (item.valuation.approve, fee.waive.request, collections.arrangement.approve); roles are data; amount bands on approval permissions.
* SYSADMIN has no customer or financial permissions. Users cannot change their own roles or roles they hold; the last active SYSADMIN cannot be removed.
* Approvals: approver must hold the type's permission and band, and must differ from the requester and from the creator of the underlying transaction (BR-AUT-002). Release by the redemption cashier is blocked (BR-AUT-003).
* Branch scope applied to all queries (single branch in this release).

## Data protection
* ID numbers encrypted with Fernet (`ID_ENCRYPTION_KEY`), searchable via keyed HMAC, masked (••••1234) unless `customer.id.view`; reveals are audited with a reason.
* DOB and address masked for roles without customer edit / ID view.
* Uploads: 10 MB limit, content type from magic bytes (PDF/JPEG/PNG), random storage keys, never publicly served.
* Audit log, ledger, cash and custody movements, term versions and documents are immutable at database level (triggers).
* Audit log reads are scoped to the user's branch (FR-AUTH-011); entries with no branch (anonymous sign-in attempts, system jobs) are visible only to SYSADMIN and AUDITOR.

## Hardening in the delivered configuration
* Containers run as non-root; API and DB ports are not published; OpenAPI docs disabled unless `EXPOSE_DOCS=true` outside production.
* API sends CSP `default-src 'none'`, X-Frame-Options DENY, nosniff, Referrer-Policy, HSTS when secure cookies are on. The frontend sends X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy.
* Structured JSON logs with request ID; passwords, tokens and ID numbers are never logged; 500 errors return a reference ID only.

## Operator responsibilities / open items
TLS termination (reverse proxy), disk and backup encryption, off-site backups, dependency and image scanning in CI,
a frontend Content-Security-Policy, retention/anonymisation (NFR-PRIV-004),
and an independent penetration test (NFR-SEC-014) remain to be done.
