# Installation, Docker and environment guide

## Requirements
* Windows 10/11 with **Docker Desktop** (WSL 2 backend), or a Linux server with Docker Engine + Compose v2.
* 2 CPU, 4 GB RAM, 20 GB disk minimum for the provisional scale (SRS AS-02).

## 1. Configure secrets
Copy `.env.example` to `.env` (never commit it) and set:

| Variable | Purpose | How to generate |
|---|---|---|
| `POSTGRES_PASSWORD` | Database password (URL-safe characters) | `python -c "import secrets;print(secrets.token_urlsafe(24))"` |
| `SECRET_KEY` | HMAC key for ID-number search hashes | `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `ID_ENCRYPTION_KEY` | Fernet key encrypting ID numbers. **Back it up separately** — losing it makes ID numbers unreadable | `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"` |
| `INITIAL_ADMIN_PASSWORD` | First SYSADMIN password (≥12 chars, changed at first sign-in) | your choice |
| `APP_ENV` | `production` (default) or `development` | — |
| `SECURE_COOKIES` | `true` when served over HTTPS | — |
| `PSMS_BIND` / `PSMS_HTTP_PORT` | Host address/port of the web UI (default `127.0.0.1:3000`) | — |
| `TZ` | Container time zone; the business date uses the `business.timezone` setting | — |

Changing `SECRET_KEY` or `ID_ENCRYPTION_KEY` after data exists breaks ID search/decryption.

## 2. Start
```powershell
docker compose up -d --build
docker compose ps          # all services healthy
```
The backend applies Alembic migrations and the base seed (permissions, roles, settings catalogue, templates, SYSADMIN)
on every start. Containers use `restart: unless-stopped`; enable "Start Docker Desktop when you sign in" on Windows so
the stack returns after a reboot. Data lives in the named volumes `psms_pgdata` and `psms_files`.

Development mode (hot reload, API docs at http://127.0.0.1:8000/api/docs):
```powershell
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

## 3. First-run configuration (in order)
1. **SYSADMIN**: sign in, change password, create staff under *Settings → Users* (OWNER ×2 recommended so policy
   approvals can follow segregation of duties, MANAGER, LOAN_OFFICER, CASHIER, CUSTODIAN, ACCOUNTANT, AUDITOR).
2. **MANAGER** proposes, **OWNER** approves under *Settings → Policies & thresholds*: enabled interest methods,
   operating currencies, payment methods, accepted ID types, ID verification requirement, loan approval threshold,
   cash tolerance and transfer threshold, disposal methods and forfeiture policy (only when legally confirmed).
3. **SYSADMIN/MANAGER**: cash drawers (*Settings → Cash drawers*); **MANAGER**: item categories and storage locations.
4. **MANAGER** drafts a loan product with every parameter chosen explicitly; a different **OWNER** approves it.
5. Replace placeholder legal text in *Documents → Templates* with owner/legal-approved wording.

## 4. Production checklist
* HTTPS: put the certificate in `certs/tls.crt` + `certs/tls.key` and run `docker compose --profile tls up -d` (or use your own
  TLS reverse proxy in front of port 3000). Set `SECURE_COOKIES=true`, keep `PSMS_BIND=127.0.0.1`.
* Email/SMS (optional): set `PUBLIC_BASE_URL`, `EMAIL_BACKEND=smtp` with `SMTP_*`, and/or `SMS_BACKEND=webhook` with
  `SMS_WEBHOOK_*` (see `.env.example`). Self-service password reset appears on the sign-in page only when email works.
  Customer reminders also need the owner-approved policy `notify.customer_reminders`. Check *Administration → Outgoing messages*.
* Encrypted backups: create a backup key (docs/BACKUP_RESTORE.md) and keep it outside this folder.
* Keep `EXPOSE_DOCS=false`; the API and database ports are not published.
* Schedule backups (docs/BACKUP_RESTORE.md) and test a restore.
* Never run `app.seed_demo` on production (it refuses when `APP_ENV=production`).
* `app.seed_history` (illustrative trading history) is for development only and also refuses to run in production.

## Linux server
Same commands. To expose on the LAN behind a proxy on the same host, keep `127.0.0.1`; otherwise bind `0.0.0.0` only with a firewall.

## Upgrades
`git pull && docker compose up -d --build` — migrations run automatically. Take a backup first.
