# MASARA OS project status

**4 December 2026. Local founder review is pending. Production remains NO-GO.**

| Checkpoint | Status |
|---|---|
| Foundation, CRM and project delivery | Phases 1 through 3 approved. Phase 3 checkpoint bcbc955. |
| Accounting, expenses and renewals | Phase 4 approved locally at 79c1e16. |
| Quotations, billing, reporting and integration | Phases 5 and 6 implemented at e6654e5. Founder review pending. |
| Final refinements | Implemented at 0813be1. Founder review pending. |
| Security and financial integrity | Phase 7 checkpoint 552d67f, rule remediation 44eed36, release corrections f2cc65f. Migration 0012 installed in both local schemas. |

## Verification history

**Clean local initialization (5 Dec 2026, expressly authorized):** all existing development business records, including recent records and archived samples, excluded from a fresh schema built with migrations 0001–0012. No application/UI/security code changed and no deployment performed. The isolated test schema was left unchanged.

- Before-change AES-256-GCM archive: `.local/backups/masara-before-clean-initialization-20261205-103504.backup`; development restore drill passed, all 243 rows matched, ledger AED 0.00. Original development database also retained as `masara_archive_20261205_before_clean`, with every row compared before replacement and no application grants. Original audit rows remain in the clean database as well, with an appended initialization event.
- Founder and retired identity rows, password verifiers, MFA state, sessions, authentication tokens/settings, finance seat, company profile, chart, categories, numbering and initialization flags copied and compared exactly. Private configuration additionally encrypted in `.local/backups/masara-private-before-clean-20261205.sealed`; existing backup key remains separately in `.local/private/backup.key`. No off-host custody claim is made.
- Original document cache retained under `.local/private/pre-clean-20261205-documents` and in the original encrypted archive. Active development document storage is empty. All business tables, including CRM history, reports, projects, billing and transactions, verified empty. Dashboard calculations for all four founders returned empty CRM activity, zero finances and empty notifications. Founder roster, seat, activation restrictions and retired-account denial passed the supported live verifier. All 29 trigger definitions and eight routines matched the original.
- After-change archive `.local/backups/masara-after-clean-initialization-20261205-103757.backup` also passed an isolated restore drill: 213 identity/configuration/security rows, no journal lines, AED 0.00. Authentication probes appended ordinary audit events and rate-limit records.
- Existing access readiness is preserved: Shahin, Abner and Hafiz still require activation; no founder has MFA enrolled. Individual successful password/MFA sign-ins were not performed. Production remains NO-GO under the existing gates.

The release-correction run passed 170 backend, 23 frontend and 15 browser tests across seven specs. The independent 4 December review at f2cc65f reran 38 targeted tests and found no remaining software blocker among the 19 findings reviewed. Historical phase reports, audit details, worked reconciliations, sample PDFs and screenshots were removed from the repository and its history on 8 December 2026 so a fresh clone carries no test material. The pre-rewrite history is kept privately in `.local/backups/masara-os-git-history-before-rewrite-20261208.bundle`. Fresh installations no longer seed sample CRM leads.

The verified archive `masara-pre-release-corrections-20261204-055023.backup` is in `.local/backups`. The populated restore on a second MySQL instance verified both issued PDFs and balanced at AED 5,700.00 per side. A synthetic production rehearsal passed preflight after all four MFA enrolments and finance approval of the opening reconciliation. The 4 December UI polish passed lint, build and Vitest.

**Demo cleanup (4 Dec 2026):** encrypted backup `masara-before-demo-cleanup-20261204-164723.backup` taken first. The only demo data was six "(sample)" CRM leads with their follow-ups and events. They were archived through the application path (leads archived, follow-ups closed, `lead.archived` events appended) rather than hard-deleted, because the runtime role has no DELETE and events are append-only. Founders, passwords, MFA, audit history and the empty books (AED 0.00) are untouched. No code, security or schema change. Two orphan PDFs remain in `.local/documents/development` (no matching document rows) for owner review.

The 4 December repository cleanup passed TypeScript, ESLint, the Vite production build and 23 Vitest tests. On disposable InnoDB instances, 167 backend tests passed on the first run and the three PDF tests passed with Edge available. Fourteen of 15 Playwright cases passed on the first run. The project creation heading timed out once, then both project cases passed on retry. All six synthetic PDF proofs rendered.

## Production gates and decision owners

- Founders own individual activation, MFA, finance-seat custody and succession, employee visibility, self-claim policy and workflow acceptance. The brand owner signs off document proofs, language and accessibility.
- The finance founder and accountant must confirm statutory details, tax treatment (the implemented opening review accepts `no_vat_charged`), fiscal year, recognition policy, cutover, numbering and reconciled openings.
- The hosting and website owners must verify route ownership, public scripts and service-worker scope. Founders must accept the shared-origin risk.
- Operations must verify MySQL file ACLs, a supported host and database, working scanner, renderer isolation and limits, off-host audit retention and alerts, capacity, release baseline and dependency attestation. Founders and operations own retention, separate off-host backup/key custody and a measured restore drill. See the [deployment and recovery procedure](docs/DEPLOYMENT_PLAN.md).

## Maintenance notes

- **Tailwind class names:** Tailwind 4 turns class names into utilities. Avoid names such as `row-2`, `ring` or `block`. A unit test guards this.
- **Form labels in tests:** React writes a textarea's value as text inside its label, so locate textareas and selects by role and name rather than `getByLabel`.

- **Finance UI timing:** forms default the bank account and subscription category once the chart loads, and finance views never render another view's data while loading. Keep that pattern when adding views.
