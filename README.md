# MASARA OS · Local founder workspace

Open **[the local login](https://127.0.0.1:8443/admin/login)** on this machine (Windows, macOS or Linux). The dashboard reads live local CRM records. Project, task and finance figures are live: finance comes from posted journals, and the development books start empty (AED 0.00) until the finance founder posts opening balances. Sign in with one of the four founder accounts below. They share one password, kept in `.local/private/founder-initial-password.txt` (restricted to the account running setup and excluded from source control). For the current local phase the custodian applied it with `scripts/set_founder_password.py`, so it signs each founder in directly; change it in **Settings** whenever you like. A fresh installation still seeds the founders in the activation-required state until that script is run. MFA is not enrolled, so the production preflight stays blocked. Browser automation uses a separate set of synthetic accounts that exist only in the test schema.

| Account | Designation | Authority |
|---|---|---|
| shahin@masaraai.com | Co-founder | The single finance seat: approves, posts and edits finance |
| fahim@masaraai.com | Co-founder | Read-only finance; submits expense requests |
| abner@masaraai.com | Co-founder | Read-only finance; submits expense requests |
| hafiz@masaraai.com | Co-founder & CEO | Read-only finance; submits expense requests |

No account has a technical administrator privilege. All other accounts, including the earlier demonstration accounts, are retired (inactive, sessions revoked, history kept).

Use the numeric loopback hostname in the link. The server checks that exact host and origin. A fresh browser may show a certificate warning because this workspace generates its own local TLS certificate. Compare the certificate against `.local/private/cert.pem` before continuing for this address. Setup does not install a system-wide trust root.

## Start and stop on Windows

Run from the repository root. Once dependencies and the frontend build exist, these commands manage only the workspace instance.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop.ps1
```

Start re-applies an ACL that restricts `.local/private` to the Windows account running it, so run it from the account that owns the workspace. Start initializes or resumes the private MySQL data directory, applies both schemas' migrations, seeds new installations and starts FastAPI with the built SPA. Wait for the HTTPS readiness message. Stop closes the development API and shuts down the verified private MySQL instance. Complete browser tests before stopping the database. The existing Windows MySQL service has its own data and service configuration.

## Set up a fresh checkout

Use Windows PowerShell, Node 24 with npm, uv, MySQL Server 8.0 with enforced CHECK constraints, and Edge for browser tests. The verified MySQL binary was 8.0.46. The default discovery path is `C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqld.exe`. If needed, set `$env:MASARA_MYSQLD` to an installed MySQL server executable. The following installs use a workspace-local Python runtime, environment and caches.

```powershell
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD '.local\python'
uv venv --cache-dir .local/uv-cache --python 3.12 .venv
uv pip sync --cache-dir .local/uv-cache --python .venv/Scripts/python.exe requirements.txt
Push-Location frontend
npm.cmd ci --cache ../.local/npm-cache
npm.cmd run build
Pop-Location
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Rebuild with `npm.cmd run build` in `frontend` after editing UI sources. The HTTPS service serves the build at `/admin/*` and the API at `/api/erp/v1/*`. No public-site files or proxy rules are needed for local use.

## Set up, start and stop on macOS or Linux

Install the tools once (macOS: `brew install uv node mysql@8.0`; Linux: your package manager's uv, Node 24 and MySQL 8.0). Setup finds keg-only Homebrew MySQL, the Oracle macOS installer and `/usr/sbin/mysqld` automatically; otherwise set `MASARA_MYSQLD`. Everywhere this README shows `.venv\Scripts\python.exe`, use `.venv/bin/python`, and `npm` instead of `npm.cmd`.

```bash
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python requirements.txt
(cd frontend && npm ci && npm run build)
scripts/start.sh
scripts/stop.sh
```

The private MySQL instance runs in its own session, so closing the terminal does not stop it; use `scripts/stop.sh`. `.local/private` is restricted with `chmod 700`. Browser tests and PDF rendering use Playwright's Chromium (Edge stays the default on Windows): run `npx playwright install chromium` once in `frontend`, or set `MASARA_BROWSER_CHANNEL=chrome` to use installed Chrome. File uploads need ClamAV (`brew install clamav`) or a `MASARA_SCANNER` command; without one, uploads are refused.

## Database, configuration and migration

Private MySQL listens on `127.0.0.1:33317`. The development and test schemas are `masara_phase1_development` and `masara_phase1_test`. Each has distinct runtime and migration credentials. Configuration rejects other environment names, takes no external database URL and fixes the host and port. Runtime credentials can read user metadata and append audit events. They cannot update user privileges, change the finance seat or alter audit history.

For migration-only setup from the repository root run `.venv\Scripts\python.exe scripts/local.py`. It starts/checks the dedicated MySQL instance, upgrades each schema to Alembic head, applies grants and seeds only empty user sets. To upgrade schemas and reapply grants without resetting the `.local/private` ACL, run `.venv\Scripts\python.exe scripts/local.py migrate`. Take a verified encrypted backup first using the command below. To inspect a single schema:

```powershell
$env:MASARA_ENV = 'development'
.venv\Scripts\python.exe -m alembic current
.venv\Scripts\python.exe -m alembic history
```

Local setup manages the development and test schemas. Keep `.local` private. It includes passwords, the self-signed key, data files, build caches and logs. Repeated setup preserves existing founder passwords. A password changed through recovery supersedes the initial handoff value.

## Sessions and local recovery

Open the account menu and select **Manage sessions** to view your current and other active sessions. You can revoke another session you own or sign out of the current one. Sessions expire after 30 minutes of inactivity or 12 hours in total.

For local recovery, the trusted machine operator verifies the account owner and issues a short-lived code:

```powershell
$env:MASARA_ENV = 'development'
.venv\Scripts\python.exe -m backend.recovery shahin@masaraai.com
```

The command prints the private handoff file path. Give its contents only to that account owner. Select **Reset password** on the login page. The code expires in 20 minutes and can be redeemed once. A newer code supersedes the previous one. Successful reset invalidates all sessions for that user. Remove the local handoff file after use. There is no email delivery in this phase.

## Verify locally

Run these after initial setup with the dedicated MySQL instance running. Browser tests start and stop their own HTTPS server on port 8444. Keep backend and browser suites sequential because both manage isolated test fixtures. To run one browser spec, pass Playwright arguments through the runner from `frontend`, for example `npm run e2e -- crm.spec`.

```powershell
.venv\Scripts\python.exe -m pytest -q
Push-Location frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
npm.cmd run e2e
Pop-Location
```

The browser runner clears the isolated test books before each spec. Captures go to the ignored `.local/screenshots` folder. Set `MASARA_SHOTS` to select another destination. The test server serves `frontend/dist`, so rebuild after changing UI sources.

For PDF proofing, run `.venv\Scripts\python.exe scripts/sample_documents.py`. It generates synthetic examples in `.local/sample-pdfs`. The renderer embeds DM Sans and needs Node, Playwright (the frontend install or `npm ci` in `tools/pdf`) and Chromium. On Windows it uses Edge. On Linux install Playwright Chromium with `npx playwright-core install chromium`. Use `MASARA_PDF_BROWSER_PATH` or `MASARA_PDF_CHANNEL` to select a browser. Production requires a sandboxed renderer.

## Founder accounts, backups and release checks

```powershell
.venv\Scripts\python.exe scripts/backup.py before-change     # encrypted, verified archive of both local schemas and the PDF cache (--env production on the host)
.venv\Scripts\python.exe scripts/restore_check.py --env development   # isolated restore drill with reconciliation
$env:MASARA_ENV = 'development'
.venv\Scripts\python.exe scripts/onboard_founders.py        # idempotent: four founders, retire the rest, seat = Shahin
.venv\Scripts\python.exe scripts/set_founder_password.py    # development only: apply the shared password file to all four founders, direct sign-in
.venv\Scripts\python.exe scripts/verify_founders.py         # live login and permission check against https://127.0.0.1:8443
.venv\Scripts\python.exe -m backend.recovery --activate shahin@masaraai.com   # individual activation code (private file)
.venv\Scripts\python.exe -m backend.recovery fahim@masaraai.com              # recovery code; --reset-mfa clears an authenticator
.venv\Scripts\python.exe scripts/local.py harden            # owner-only ACLs on .local folders (set MASARA_SERVICE_ACCOUNT if needed)
.venv\Scripts\python.exe scripts/preflight.py               # production gate (needs MASARA_ENV set); exits 1 while blockers remain
```

`scripts/local.py migrate` applies migrations up to 0012.

- 0009: separate auth identity, two-factor, credential epoch, issued-document triggers, file hashes and seat checks
- 0010: tax-policy reference and cutover date
- 0011: postings, closes and allocations bound to the seat holder's live session; advances as open items; per-kind document lifecycle; bank references; stored report previews

Migration 0012 adds current database authorization checks, document issue provenance and opening reviews.

The shared initial password opens no session. Each founder activates with an individual custodian code (`--activate`) on the Activate or reset page. Preflight checks:
- the exact four-founder roster and the seat holder
- activation and two-factor for every founder
- statutory details, the recorded tax policy, cutover date and an opening review for the current ledger and policy
- the scanner, backup key and production profile

For an authorized future production onboarding, the host must pass the scanner, key, profile and roster checks. Set `MASARA_ONBOARDING=1` with `MASARA_ENV=production` for the restricted setup service. Use the existing login, activation and MFA routes. The seat holder can read the chart, counterparties and events, edit the company profile, record openings and approve their reconciliation. The opening-review GET and POST contract is in [API design](docs/API_DESIGN.md). Run preflight and restart without the onboarding flag for normal service. A local profile always reports a production blocker.

Restore checks accept `--env production` and `--target-profile <private-json>` for a dedicated recovery host. Supply `host`, `port`, `user`, `password` and, for a remote host, `ssl_ca`. The drill creates its own unique schema and PDF folder. Keep the archive and its separate encryption key in custodian-controlled storage.

Production requires all external sign-offs in [project status](PROJECT_STATUS.md) and a passing preflight on the target host.

## Finance database notes

Migration 0006 creates SQL procedures and triggers that guard the ledger. With binary logging on, MySQL only lets the migration account create them when `log_bin_trust_function_creators` is enabled, so `scripts/local.py migrate` sets it on the dedicated local instance before running Alembic. The runtime account can read journals but never write them directly: every posting goes through the `post_entry` procedure. Downgrading below 0006 is refused once any financial event or expense request exists.
