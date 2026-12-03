# Security design

Protect confidential client material, founder credentials, business financial records and the public Masara AI website. The browser, uploads, document content, search terms and import files are untrusted inputs. The API authenticates the caller and authorizes each action and object. Database constraints, isolated credentials and recoverable backups provide additional controls.

## Threats and controls

| Threat | Preventive control | Verification |
|---|---|---|
| Account takeover or enumeration | Individual invited identities, generic reset/login responses, password hashing, throttled authentication, session revocation and protected founder recovery. | Compare public responses. Check rate limits, token expiry/consumption, reset invalidation and recovery audit. |
| Cross-site request or script-driven action | CSRF token, exact Origin validation on unsafe requests, restrictive cookies, output encoding, CSP and reviewed same-origin public scripts. | Browser tests reject missing/wrong tokens and origins, check cookie scope and safe content rendering. |
| Broken object access / privilege escalation | Deny by default, bounded writable fields, current role and object predicates on lists, totals, search, private files, exports and jobs. | Matrix tests with a second project/party and an employee who is also admin. |
| Duplicate or altered accounting | Seat check inside transaction, journal gateway, source keys, period locks, append-only history and restricted DB grants. | Concurrent action, rejected direct write, closed-period and restored-ledger tests. |
| Injection and hostile uploaded content | Bind SQL parameters, allowlist sort keys, escape text in templates, check file types and sizes, quarantine uploads and authorize downloads. | Review query parameters, error handling, MIME/signature mismatches, archive limits and isolated renderer. |
| Backup theft or tampering | Encrypt in transit and at rest, separate backup identity and keys, restricted off-server history with tested recovery. | Recover to a clean environment and reconcile files/ledger to manifests. |
| Information leakage through diagnostics | Redact secrets, email reset tokens, document contents and bank details. Correlate by request ID. | Inspect error responses, logs, monitoring, audit and referrer headers. |

## Sessions, credentials and recovery

- Use an established Argon2id password verifier with unique salts and calibrated memory/time for the target server. Support long passphrases, block commonly compromised passwords through an approved local check and migrate hashing parameters on verified login. Keep signing/encryption secrets outside the repo.
- Use random opaque session tokens (at least 256 bits), retain only digests in MySQL, rotate on login, password/authority change and step-up. Proposed defaults are 30 minutes idle and 12 hours absolute, with shorter recent-auth windows for seat transfer/recovery and high-impact finance actions. Logout removes the server session. Disablement and password reset invalidate all sessions via auth epoch.
- Proposed production session cookie `__Secure-masara_erp_session` is Secure, HttpOnly, SameSite=Strict, host-only, Path=`/api/erp/v1/`. Omit Domain. The SPA obtains user state and a session-bound CSRF token from the API. Keep CSRF token in memory and send a custom header on writes. Prefix the anonymous challenge cookie separately, rotate after login and reject ambiguous duplicate session cookies. Development should exercise HTTPS cookie behavior locally. [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- Require exact allowed origin. Use same-origin Fetch Metadata as defense in depth. No credentialed wildcard CORS, no state-changing GET. Apply login/reset throttling per account-derived key and trusted client IP with progressive cooldown, bounded work and generic responses. Trust forwarding headers only from configured proxies.
- Generate strong single-use purpose-bound activation/reset tokens, store only digests for verification and expire quickly (proposed reset 20 min). Deliver only to pre-verified addresses using a fixed configured ERP origin. A mail job that needs the clear secret must have a short-lived encrypted envelope and isolated decryption permission. Strip token from the address bar after handoff, set no-referrer/no-store and redact logs. Completing a reset atomically consumes the token and invalidates competing tokens and sessions. Keep recovery pages free of third-party scripts.
- Reserve a pending-auth state, authenticator abstraction, recovery-factor lifecycle and session assurance level for MFA. Pending-auth sessions cannot call business endpoints. Approve enrollment/recovery for founders before activating a factor in a later increment. Require recent password verification for sensitive V1 tasks while MFA is pending. Handle finance-holder credential recovery separately from ordinary employee support.

## Same-origin and deployment boundary

The requested public site and ERP URLs share scheme, host and port. A path and cookie Path do not provide browser-origin isolation. A compromised script served by the public site could make same-origin calls with a founder's session. CSRF and cookie flags address other threats. Inventory public third-party scripts, root service workers, content injection surfaces, cache rules and shared operator credentials. Verify compatibility with the site owner in staging. Where same-origin exposure is unacceptable, seek explicit owner approval for a separately originated ERP or another isolation design before launch. [Same-origin model](https://developer.mozilla.org/en-US/docs/Web/Security/Same-origin_policy)

Serve the SPA without third-party analytics, remote fonts or open script hosts. Use restrictive CSP (self-hosted scripts, controlled style policy, object-src none, base-uri none, frame-ancestors none, connect-src self), nosniff, restrictive referrer policy and HTTPS. Limit cacheable paths to fingerprinted static files. Return private/no-store for authenticated APIs, rendered docs, reset pages and error responses. Coordinate site-wide HSTS or domain-wide headers with the public website owner.

## Data, files and rendering

1. Accept structured typed inputs with bounds on length, amount, precision, page size and date span. Keep application and migration credentials separate. Parameterize SQL, explicitly map update fields and allowlist identifiers for sorting/grouping. Avoid untrusted HTML in notes, charts and templates.
2. Authenticate uploads and check parent permission on creation, listing and download. Use byte-based MIME verification, size/count limits, safe filenames and opaque storage keys outside all web roots. Quarantine until a scanner approves. Treat missing scanner as pending/unavailable. Contracts/receipts accept approved PDF/image types. Broader project types require policy approval. Disable executable/active inline previews. Serve attachment content with a safe disposition.
3. Render server-owned templates with escaped text and packaged fonts/images, fixed asset identifiers and a custom fetcher. Deny arbitrary URLs, local file paths and outbound networking. Isolate PDF rendering with CPU, memory, page and timeout limits. XLSX writes untrusted text as string cells, neutralizes spreadsheet-formula interpretation and exports AED values as numeric cells where Excel can represent their significant digits safely. For larger values use an explicitly labeled exact decimal-text amount and exact server-computed total. Never silently round the ledger to fit a spreadsheet. Store/re-authorize artifacts privately.
4. A published artifact is immutable, checksum-addressed and tied to its source version. Use private streaming downloads by default. Short-lived signed URLs require a separate review of revocation/caching. Workers resolve source access and never run finance commands.
5. Administrative screens cannot impersonate, assign the seat, rewrite founder email, mint a founder password or edit policy via generic settings. Separate runtime, reporting/worker, controlled posting routine, migration, backup and recovery permissions. Secrets and database ports remain private. Apply least privilege to each table family and storage prefix.

## Audit, monitoring and incident handling

Business commits append actor, target, action, effective date, UTC time, request ID, reason and sanitized before/after changes in the same transaction. Rejected access and failed login events are recorded separately even when business changes roll back. System jobs use explicit system identity and initiator context. Runtime roles can append audit records but cannot update/delete them. Checkpoint ordered event digests to independently protected off-server storage and verify them during recovery. This supports tamper detection against privileged access.

Monitor repeated auth failures, role/seat changes, high-risk postings, denied writes, scanner/render failures, missed backups, jobs stalled beyond lease and storage capacity. Deliver alerts to named operators through an approved internal channel. Restrict logs to authorized staff. Audit exports and access to finance evidence. Approve privacy, retention and deletion windows before launch, preserving accounting records subject to the applicable retention decision.

If compromise is suspected, contain ERP ingress, revoke affected sessions, rotate exposed credentials, preserve audit/backup evidence, reconcile suspect postings via source references and restore only to an isolated environment first. Record incident owner and timeline. Require finance and operator sign-off before reopening posting. [Recovery procedure](DEPLOYMENT_PLAN.md)


## Phase 5 and 6 addendum

PDF and preview HTML are built from server-escaped snapshots; previews render in sandboxed iframes without scripts. PDF files are cached under `.local/documents` (private). Report exports neutralise spreadsheet formulas and are audited. Fonts are embedded locally; no network requests are made while rendering.

## Final refinements addendum

Password changes run through the `change_password` DEFINER procedure (the runtime user still cannot write `users`): compare-and-set of the stored hash, `password_initial` cleared, every other session deleted, audit row `password.changed`. The endpoint is rate limited per account and rejects passwords shorter than 12 characters, equal to the current or initial password, containing the email name, or with fewer than six distinct characters. The shared initial password lives only in `.local/private`; `scripts/preflight.py` fails production while any active user still has `password_initial`. Fonts are embedded from local files, so rendering makes no network requests. PDF printing is Linux compatible: `MASARA_PDF_BROWSER_PATH`, `MASARA_PDF_CHANNEL`, `MASARA_PDF_NO_SANDBOX=1` and `MASARA_PDF_DRY_RUN=1` control the renderer outside production (production ignores both). Since revision 0011 the shared initial password opens no session at all: activation is only by an individual custodian code, and `post_entry`, `close_period` and the settlement trigger accept an actor only when the connection carries that seat holder's own live session (`@masara_session`, matched by digest).

## Phase 7 addendum

Supersedes the 12-character rule above. Full register and evidence: [consolidated remediation report](CONSOLIDATED_REMEDIATION_REPORT.md).

- **Identities.** `auth_<env>` handles sign-in, sessions, credentials and two-factor state. `runtime_<env>` cannot read password hashes or MFA secrets, cannot create or change sessions (it refreshes activity through `touch_session`), and cannot delete documents. `post_entry`, `close_period` and the settlement trigger accept only the current finance-seat holder.
- **Activation.** A founder on the shared initial password can only use `/me`, password change, reauth and logout. Every other route returns 403 with `X-Account-State: activation`. Custodian activation and recovery codes (`python -m backend.recovery`) are single use, expire after 20 minutes and are bound to the credential epoch, so any credential change voids them.
- **Passwords.** 14–256 characters, and not the name, the company name, the initial password or the current one.
- **Two-factor.** TOTP (RFC 6238). The secret is sealed with AES-GCM under `mfa_key`. Replay is refused. There are 8 hashed single-use recovery codes, and the custodian can reset MFA (`--reset-mfa`, audited). Sign-in issues an `mfa`-stage session, valid 5 minutes, that opens nothing until the code is verified, and the session ID is rotated afterwards. Two-factor is mandatory for the finance seat in production.
- **Recent authentication.** Manual journals, openings, reversals, closes, invoice voids, payment reversals, the company profile and MFA changes need a password (and code) confirmation within 15 minutes. This shows as `X-Account-State: reauth`, and the UI asks and retries once.
- **Files.** Uploads authenticate before reading any byte. Content is checked against its type and scanned fail-closed (Defender, ClamAV or `MASARA_SCANNER`). SHA-256 is verified on every download. Cached PDFs are verified, atomic and kept per environment.
- **Renderer.** Real Chromium sandbox, no JavaScript, offline, only the input file and `data:` resources, no secrets in its environment, and a bounded queue.
- **Headers.** Route-specific CSP is preserved. The app CSP sets `worker-src 'none'` and `frame-ancestors 'none'`. Requests carrying `Service-Worker` are refused. HSTS is on in production. Logout sends `Clear-Site-Data`.
- **Transparency.** Self-approvals (which need a note), manual journals, opening balances and reversals are listed to every founder in notifications.
- **Audit.** Rows carry target and detail. Session denials are recorded only for real sessions.
- **Local ACLs.** `scripts/local.py harden` limits `.local/private`, `documents`, `backups` and `mysql-data` to the workspace account and `MASARA_SERVICE_ACCOUNT`.
