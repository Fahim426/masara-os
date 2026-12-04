# MASARA OS · Local founder workspace

Open **[the local login](https://127.0.0.1:8443/admin/login)** on this Windows machine. The dashboard reads live local CRM records. Project, task and finance figures are live: finance comes from posted journals, and the development books start empty (AED 0.00) until the finance founder posts opening balances. Sign in with one of the four founder accounts below. They share one initial password, kept in `.local/private/founder-initial-password.txt` (restricted to the Windows account running setup and excluded from source control). Each founder activates through an individual custodian-issued code. The shared password opens no session. Browser automation uses a separate set of synthetic accounts that exist only in the test schema.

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

## Database, configuration and migration

Private MySQL listens on `127.0.0.1:33317`. The development and test schemas are `masara_phase1_development` and `masara_phase1_test`. Each has distinct runtime and migration credentials. Configuration rejects other environment names, takes no external database URL and fixes the host and port. Runtime credentials can read user metadata and append audit events. They cannot update user privileges, change the finance seat or alter audit history.

For migration-only setup from the repository root run `.venv\Scripts\python.exe scripts/local.py`. It starts/checks the dedicated MySQL instance, upgrades each schema to Alembic head, applies grants and seeds only empty user sets. To upgrade schemas and reapply grants without resetting the `.local/private` ACL, run `.venv\Scripts\python.exe scripts/local.py migrate`. Take a dump first; see the phase reports for the backup pattern. To inspect a single schema:

```powershell
$env:MASARA_ENV = 'development'
.venv\Scripts\python.exe -m alembic current
.venv\Scripts\python.exe -m alembic history
```

Development and test are the only recognized values. Keep `.local` private. It includes passwords, the self-signed key, data files, build caches and logs. Repeated setup preserves existing founder passwords. A password changed through recovery supersedes the initial handoff value.

## Sessions and local recovery

Open the account menu and select **Manage sessions** to view your current and other active sessions. You can revoke another session you own or sign out of the current one. Sessions expire after 30 minutes of inactivity or 12 hours in total.

For local recovery, the trusted machine operator verifies the synthetic account owner and issues a short-lived code:

```powershell
$env:MASARA_ENV = 'development'
.venv\Scripts\python.exe -m backend.recovery shahin@masaraai.com
```

The command prints the private handoff file path. Give its contents only to that account owner. Select **Reset password** on the login page. The code expires in 20 minutes and can be redeemed once. A newer code supersedes the previous one. Successful reset invalidates all sessions for that user. Remove the local handoff file after use. There is no email delivery in this phase.

## Verify locally

Run these after initial setup with the dedicated MySQL instance running. Browser tests start and stop their own HTTPS server on port 8444. Keep backend and browser suites sequential because both manage isolated test fixtures. To run one browser spec, pass Playwright arguments through the runner from `frontend`, for example `..\.venv\Scripts\python.exe ..\scripts\browser_tests.py crm.spec`.

```powershell
.venv\Scripts\python.exe -m pytest -q
Push-Location frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
npm.cmd run e2e
Pop-Location
```

The browser suite empties the finance tables of the isolated test schema before it runs, then writes desktop, tablet, mobile and dark-mode captures to the git-ignored `.local/screenshots` (set `MASARA_SHOTS` to another folder to keep a set as evidence; reviewed sets are archived in [docs/archive/screenshots](docs/archive/screenshots/)). After signing in, open [CRM and sales](https://127.0.0.1:8443/admin/crm), [Projects](https://127.0.0.1:8443/admin/projects), [My Workspace](https://127.0.0.1:8443/admin/workspace), [Finance](https://127.0.0.1:8443/admin/accounts) or [Subscriptions & Renewals](https://127.0.0.1:8443/admin/subscriptions). The [Phase 5 report](docs/archive/reports/PHASE_5_COMPLETION.md) records quotations, invoices, payments, document rendering and migration 0007; the [Phase 6 report](docs/archive/reports/PHASE_6_COMPLETION.md) records reports, timelines, search and notifications. Screenshots are in [Phase 5](docs/archive/screenshots/phase5/) and [Phase 6](docs/archive/screenshots/phase6/); synthetic sample PDFs are in [docs/samples](docs/samples/) and regenerate with `.venv\Scripts\python.exe scripts/sample_documents.py`. PDF generation needs Node and Playwright (`npm ci` in `tools/pdf`, or the frontend install) and a Chromium engine: Microsoft Edge on Windows, or on Linux Playwright's own Chromium (`npx playwright-core install chromium`, free; set `MASARA_PDF_NO_SANDBOX=1` inside containers, `MASARA_PDF_BROWSER_PATH` or `MASARA_PDF_CHANNEL` to choose a browser). Documents are set in DM Sans, embedded from local files. The [Phase 4 report](docs/archive/reports/PHASE_4_COMPLETION.md) records the accounting rules, migration 0006, worked AED examples, verification and limitations. The [Phase 3 report](docs/archive/reports/PHASE_3_COMPLETION.md) records the delivery features, migration 0005, verification and limitations. The [Phase 2 report](docs/archive/reports/PHASE_2_COMPLETION.md) records migration, verification and limitations. See the [Phase 1 completion report](docs/archive/reports/PHASE_1_COMPLETION.md) for verified results, file inventory and limitations. The [requirements index](docs/PRODUCT_REQUIREMENTS.md) links to the longer-term architecture.

## Founder accounts, backups and release checks

```powershell
.venv\Scripts\python.exe scripts/backup.py before-change     # encrypted, verified archive of both local schemas and the PDF cache (--env production on the host)
.venv\Scripts\python.exe scripts/restore_check.py --env development   # isolated restore drill with reconciliation
$env:MASARA_ENV = 'development'
.venv\Scripts\python.exe scripts/onboard_founders.py        # idempotent: four founders, retire the rest, seat = Shahin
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

Preflight is expected to fail until the founder, accountant and hosting steps in the [Phase 7 report](docs/CONSOLIDATED_REMEDIATION_REPORT.md#remaining-blockers) are done. `scripts/browser_tests.py` empties the test books before **each** spec file, so specs are independent and order does not matter.

## Finance database notes

Migration 0006 creates SQL procedures and triggers that guard the ledger. With binary logging on, MySQL only lets the migration account create them when `log_bin_trust_function_creators` is enabled, so `scripts/local.py migrate` sets it on the dedicated local instance before running Alembic. The runtime account can read journals but never write them directly: every posting goes through the `post_entry` procedure. Downgrading below 0006 is refused once any financial event or expense request exists.
