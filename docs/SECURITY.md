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
* API sends CSP `default-src 'none'`, X-Frame-Options DENY, nosniff, Referrer-Policy, HSTS when secure cookies are on. The frontend sends a Content-Security-Policy (same origin only; `'unsafe-inline'` for the Next.js bootstrap), Cross-Origin-Opener/Resource/Embedder-Policy, X-Frame-Options, nosniff, Referrer-Policy and Permissions-Policy.
* Scans (docs/TESTING.md): pip-audit and npm audit clean, Bandit 0 findings, OWASP ZAP baseline 0 failures.
* Structured JSON logs with request ID; passwords, tokens and ID numbers are never logged; 500 errors return a reference ID only.

## HTTPS (NFR-SEC-005)
`docker compose --profile tls up -d` starts a TLS front door (`frontend/tls-proxy.mjs`, on the frontend image): TLS 1.2
minimum with AEAD ciphers only, `Strict-Transport-Security: max-age=31536000; includeSubDomains` on every response and
HTTP→HTTPS redirect (308). Checked on 29 Nov 2026: TLS 1.1 handshake refused, TLS 1.2 and 1.3 accepted, HSTS present.
Use a certificate from a real CA; `scripts/make-cert.py` makes a self-signed one for testing only. Set
`SECURE_COOKIES=true`. Any other terminator (nginx, Caddy, IIS ARR, a cloud load balancer) can be used instead.

## Outgoing email and SMS
Messages are queued in the database and sent by the worker; a provider outage never blocks a posting. Customers are
messaged only on contacts with recorded consent. Password-reset links are single-use, valid 30 minutes, stored only
as a keyed hash, and their text is removed from the message log once sent; requests answer identically whether or not
the account exists. SMTP uses STARTTLS or implicit TLS; the SMS webhook must use https.

## Retention and anonymisation (NFR-PRIV-004)
With the owner-approved `privacy.retention` policy, an owner-approved run anonymises customers past the period (all
contracts closed, no credit): names, profile, contacts, ID numbers, photos and uploaded documents (files deleted) and
message text. Contracts, ledger, payments, custody and cash records, issued documents and the audit trail are kept as
legal records. Each anonymisation is audited without personal data.

## Backups
`scripts/backup.ps1` / `backup.sh` encrypt both files with AES-256-GCM (`app.backup_crypto`) when a backup key is set;
the key is passed to the container by name, never on a command line. Keep the key in a password manager or a file
outside the repository — without it no backup can be restored.

## Operator responsibilities / open items
Host disk/volume encryption (BitLocker, LUKS), the off-site copy of backups in a separate account, WAL archiving,
running the scans in CI on every change, and an independent penetration test (NFR-SEC-014) remain operations tasks.
