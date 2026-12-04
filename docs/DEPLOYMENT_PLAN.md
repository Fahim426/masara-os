# Local development, deployment and recovery

**Current evidence.** The inspected workspace contains the reference brand kit and an empty `.dist` directory. It has no public-site application, proxy configuration, hosting manifest or database connection settings. The public page reader did not provide deployment evidence. No production platform, path ownership, database access or hosting subscription is assumed. All deployment steps below are future work after approval.

## Hosting decision tree

| Verification with hosting owner | Acceptable path |
|---|---|
| Edge can route by path and host can run containers, persistent private storage and scheduled jobs | Stage the modular monolith with Compose or the host's compatible process manager behind the existing edge. Keep ERP services and volumes private. |
| Edge can route by path but public host cannot run the ERP runtime | Run ERP on a separate private upstream with compatible MySQL/renderer/storage. Existing edge routes only the two ERP prefixes. Authenticate or privately network that upstream. Verify backup latency and service ownership. |
| Host can run native processes but disallows containers | Use pinned equivalent FastAPI, static assets, MySQL InnoDB, renderer and scheduler only after a staging compatibility test. Local development still uses Compose. |
| Edge cannot reserve the required paths, existing `/admin` conflicts, or same-origin risk is unacceptable | Hold production changes. Present verified options to the owner, including a separately originated ERP if approved. Keep the requested path contract as the target until the owner resolves the conflict. |

Discover proxy type and privileges, current rewrites/redirects, public API prefixes, CDN cache keys, TLS termination, upload/body timeouts, service-worker scope, public scripts, mail relay, supported MySQL features, PDF libraries, available storage, available operator time and off-server backup destination. Record redacted evidence in the deployment change record. A technology fingerprint from a public page would not establish these capabilities.

## Local and staging environments

1. After build authorization, use separate Compose project names, synthetic identities, credentials and private volumes. Bind local ingress to loopback. Expose only the ERP proxy to the browser. Use a disposable public-site fixture to exercise routing.
2. Pin reviewed dependencies and compatible runtime versions. Verify the chosen MySQL actually enforces CHECK constraints and locking reads, register DB roles and test PDF rendering with real asset/font packaging. Run Alembic with a dedicated migrator. Bootstrap synthetic policy and the four named test users including one seat.
3. Use a local email capture sink for activation/reset, a private file volume, a functioning scanner and a scheduled runner. Render frozen PDFs and XLSX locally with bounded resources. Use fake external recipients and synthetic documents.
4. Promote the same built release to isolated staging with its own schema, storage, secrets and mail restrictions. Rehearse a fresh install, upgrade, path routing, TLS, sessions, backup/restore and rollback. Set production secrets separately and record their custodians.

## Edge route contract

| Request | ERP/public handling | Acceptance probe |
|---|---|---|
| `/admin` and `/admin/` | Enter ERP, resolve authenticated dashboard or login once. | No redirect loop. New user cannot see a protected view. |
| `/admin/login`, `/admin/dashboard`, `/admin/crm`, `/admin/projects`, `/admin/accounts`, `/admin/reports` | Serve ERP entry point for HTML navigation. Backend API independently enforces authorization. | Direct URL, refresh, back/forward and session expiry. |
| `/admin/assets/*` | Serve only fingerprinted immutable files or static 404. | Missing script never receives HTML. Vite base resolves nested pages. |
| `/api/erp/v1/*` | Exact prefix to FastAPI, ahead of catch-alls. Private/no-store for protected data, JSON errors. | Anonymous GET returns appropriate 401, unauthorized write 403, unknown endpoint JSON 404. |
| `/administer`, `/api/other`, `/` and every existing public route | Existing public handler. Match prefix boundaries exactly. | Compare known public landing, links, static assets, forms, APIs, redirects, headers and cache behavior against redacted baseline. |
| Storage keys, backups, metrics and health endpoints | Private network or authenticated operator access only. | No direct public file listing/download, SQL listener or operator UI. |

Keep public config edits minimal, versioned and owner-reviewed. Serve approved public assets and the ERP shell from distinct roots. Prevent broad rewrites of all 404s to the SPA. Set trusted forwarded-header sources, TLS, request/body limits, private cache exclusions, error handling and upstream timeouts. Use comparable public-side measurements in staging and a small owner-approved release smoke check.

## Production promotion and rollback

| Gate | Required evidence |
|---|---|
| Identity and policy | Finance designee and custodians identified, employee/access review completed, verified activation/reset delivery, protected succession rehearsed, tax/recognition/openings and numbering approved. |
| Runtime and isolation | Target host proven, correct fonts/native renderer and scanner, private database/files, restricted credentials, public route baseline and shared-origin risk reviewed. |
| Data and recovery | Tested migration/rollback, reconciled opening AR/AP and balances, common SQL/file backup manifest, off-server keys and a successful timed recovery drill. |
| Release | Owners approve release and change window. Record release digest, migration versions, ERP routing diff, previous config, health/metric thresholds, on-call contact and stop conditions. |

During the release window, snapshot config/data, quiesce ERP writes for incompatible migrations, apply reviewed migration with dedicated credentials and validate constraints, trial balance and file counts. Start API in maintenance/read-only mode until checks pass. Test local health, routing, founder login, scoped access and representative read paths. Enable writes only after finance/operator approval. Track API failures, auth anomalies, job lag, file space, backup freshness and posting failures.

On route regression revert only the ERP edge change and verify public baselines. On application failure stop new ERP writes/jobs, preserve logs and record the last committed source/number. Roll back to a binary compatible with the current schema when possible. Prefer an additive forward fix after irreversible data migrations. Restoring an earlier backup over accepted postings could lose official transactions. Restore into a new isolated environment, reconcile the intervening events with finance, approve cutover and retain the failed environment for evidence. Never reuse an issued number.

### Phase 7 production prerequisites

`scripts/preflight.py` must exit 0 on the production host. The deployment shape is unchanged: ERP at `masaraai.com/admin`, API at `masaraai.com/api/erp/v1`, no subdomain.

1. **Profile.** Create `.local/private/production-runtime.json` (never committed) with:
   - `origin`: `https://masaraai.com`
   - `hosts`: `["masaraai.com"]`
   - `db_host` and `db_port`
   - `trusted_proxies`: the edge addresses only
   - `signing`: at least 32 random characters (request-token signing key)
   - `mfa_key`: 32 random bytes, hex
   - `runtime_production` and `auth_production` credentials

   `MASARA_ENV=production` refuses to start without these (or when the founder roster is wrong), then enables HSTS and mandatory two-factor for the finance seat. Uploads are refused in production unless a malware scanner is available.
2. **Founders.** Each founder activates an individual password and enrols two-factor. Shahin holds the seat.
3. **Statutory values.** The accountant-approved tax-policy reference and the cutover date are recorded in the company profile. Normal startup and ordinary posting additionally require the statutory profile, four activated MFA-enabled founders and a current opening reconciliation review. The restricted onboarding mode and its approval command are documented in the local runbook.
4. **Host baseline.** A malware scanner is installed. MySQL runs on a supported release, re-verified with the full suite and restore drill. Node, Python and Edge or Chromium are patched. MySQL and the API run as a dedicated service account named in `MASARA_SERVICE_ACCOUNT`, and `scripts/local.py harden` has been run.
5. **Backups.** `scripts/backup.py` is scheduled, with the archives and `backup.key` copied off-host under separate custody. `scripts/restore_check.py` is rehearsed and its timings recorded.
6. **Shared origin.** The founders and the website owner accept the residual risk that public-site scripts can act with a signed-in founder's same-origin authority and that a root-scoped service worker can intercept ERP navigation. The website owner enforces the following controls on masaraai.com.
   - no third-party scripts
   - no service worker
   - a strict CSP
   - edge routing of `/admin` and `/api/erp/v1` only to the ERP

## Backups and disaster recovery

Proposed targets for founder approval are **RPO ≤ 15 minutes** and **RTO ≤ 4 hours** for both ledger and evidence. RPO measures the newest consistent recoverable DB/file point. RTO runs from declared outage to approved usable service. Confirm retention, residency, cost, recovery custody and feasibility with the hosting owner.

- Take at least nightly consistent full InnoDB backups, retain binary logs continuously off-server with delivery inside RPO. Copy immutable document objects and checksummed manifests at a matching frequency. Track the last DB position/UTC instant for which all referenced bytes exist off-server. Backup job and alert when that joint watermark lags.
- Encrypt transfer and storage. Protect off-server versions from ordinary app/host deletion, restrict restore access and keep decryption keys/recovery instructions separately under named custody. Include template versions, fonts with permitted licenses, migration history, config inventory and a recoverable artifact release. Example retention for sizing is 30 daily copies plus monthly archives subject to a signed policy.
- On disaster, freeze writes where possible, note incident time and latest common manifest. Restore full DB on a clean private host, replay to the approved point, verify every referenced object's digest, keys, schema and grants. Keep mail/reminders disabled while validating to avoid duplicate external delivery.
- Invalidate restored sessions and outstanding activation/reset tokens, rotate secrets if compromise is suspected, reconcile issued numbers, journals, open items, VAT, bank balances and pending jobs against independent evidence. Regenerate only missing derivative artifacts when the exact source/template matches. Missing original receipts or signed contracts remain recovery exceptions.
- Rehearse before launch and at least quarterly as a proposed cadence. Record actual data loss interval, time-to-service, selected backup position, file discrepancies and finance/operator sign-off. Re-enable ingress and jobs only after ownership of the recovery point and any post-point official activity is resolved. Communicate recovery status internally through the approved operator channel.
