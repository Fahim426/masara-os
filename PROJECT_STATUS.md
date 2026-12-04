# MASARA OS · Project status

**Updated 4 December 2026. Release corrections are ready for founder review. Production remains NO-GO.**

| Phase | State | Evidence |
|---|---|---|
| 0 · Architecture | Complete | [Planning pack](docs/PRODUCT_REQUIREMENTS.md) |
| 1 · Private foundation | Complete | [Phase 1 report](docs/archive/reports/PHASE_1_COMPLETION.md) |
| 2 · CRM, sales and redesigned shell | Complete and verified | [Phase 2 report](docs/archive/reports/PHASE_2_COMPLETION.md) |
| 3 · Projects and team management | Complete, verified and approved (checkpoint ed86407) | [Phase 3 report](docs/archive/reports/PHASE_3_COMPLETION.md) |
| 4 · Accounting, expenses, subscriptions and renewals | Complete, verified and approved locally (checkpoint de65771) | [Phase 4 report](docs/archive/reports/PHASE_4_COMPLETION.md) |
| 5 · Quotations, invoices and payments | Complete and verified locally · awaiting founder review | [Phase 5 report](docs/archive/reports/PHASE_5_COMPLETION.md) |
| 6 · Reports and system integration | Complete and verified locally · awaiting founder review | [Phase 6 report](docs/archive/reports/PHASE_6_COMPLETION.md) |
| Final refinements before Phase 7 | Complete and verified locally · awaiting founder review | [Refinements report](docs/FINAL_REFINEMENTS_REPORT.md) |
| Pre-production cleanup | Complete and verified locally · awaiting founder review | [Cleanup report](docs/CLEANUP_REPORT.md) |
| 7 · Security and financial-integrity remediation | Implemented locally. Subsequent verification and corrections are recorded below. | [Consolidated remediation report](docs/CONSOLIDATED_REMEDIATION_REPORT.md) |
| 7b · Rule remediation after [final verification](docs/FINAL_VERIFICATION_REPORT.md) | Reviewed at 8553769. The findings and their corrections are recorded below. | [Rule remediation report](docs/RULE_REMEDIATION_REPORT.md) |
| Remaining release blockers | Nine failures, ten locally actionable partial findings and Dubai report dates corrected locally. Awaiting founder review. | [Release corrections](docs/RELEASE_CORRECTIONS_REPORT.md) |

## Last checkpoint

**Correct remaining local release blockers** follows the [independent review of 8553769](docs/RULE_VERIFICATION_REPORT.md). Migration 0012 is installed in both local schemas. Prior migration files and existing business records were preserved.

- The verified pre-change backup is `masara-pre-release-corrections-20261204-055023.backup`. The populated test restore balanced at AED 5,700.00 on each side and verified both issued PDFs on a second local MySQL instance.
- The corrected workflows were checked against real InnoDB, including backdated operations, reversals, concurrent changes and Dubai midnight. A synthetic production-profile rehearsal passed preflight only after all four founders enrolled MFA and the finance founder approved the opening reconciliation.
- The actual workspace remains blocked for production. The correction report records test results, outstanding sign-offs and hosting evidence. [Release corrections report](docs/RELEASE_CORRECTIONS_REPORT.md)

**UI polish (4 Dec 2026):** shared styles only (`frontend/src/app.css` table density, row hover, edge padding; `style.css` base line-height). No backend, API, security or schema change. Removed ignored Python caches and Playwright results. Lint, build and Vitest pass; browser suites not re-run.

**Demo cleanup (4 Dec 2026):** encrypted backup `masara-before-demo-cleanup-20261204-164723.backup` taken first. The only demo data was six "(sample)" CRM leads with their follow-ups and events. They were archived through the application path (leads archived, follow-ups closed, `lead.archived` events appended) rather than hard-deleted, because the runtime role has no DELETE and events are append-only. Founders, passwords, MFA, audit history and the empty books (AED 0.00) are untouched. No code, security or schema change. Two orphan PDFs remain in `.local/documents/development` (no matching document rows) for owner review.

## History

Rule remediation was checkpointed at 8553769 after the Phase 7 checkpoint c719108. The independent review above reopened nine failures and ten partial findings.

Phases 1 to 4 were approved at checkpoints ed86407 (Phase 3) and de65771 (Phase 4); Phases 5 and 6 at 75bdb80; final refinements at c611e6f. Each phase's evidence, worked AED reconciliations and limitations are in `docs/archive/reports`. Backups taken before each migration are in `.local/backups`.

## Operating notes

- The private files in `.local/private` are readable by the workspace account. Commands that touch them may need to run outside the agent sandbox.
- **Starting the development API:**
  - Use `scripts/start.ps1`.
  - Alternatively, set `MASARA_ENV=development` and run `scripts/serve.py`. To stop it, create the file `.local/development.stop`.
  - `scripts/local.py migrate` upgrades both schemas and reapplies grants without resetting the private-folder ACL. It sets `log_bin_trust_function_creators` on the dedicated instance so the migration account can create the finance triggers.
- **The test server serves `frontend/dist`.** Run `npm run build` before browser tests after editing UI sources.
- **Running one browser spec:** run `scripts/browser_tests.py <spec>` from `frontend`. The runner empties the finance tables of the **test** schema first (`tests/ledger_reset.py` refuses any other schema), so `finance.spec.ts` sees deterministic FN numbers. The runner empties the books before every spec file, so specs are independent. Captures go to `.local/screenshots` (ignored); set `MASARA_SHOTS` to keep a set.
- **Tailwind class names:** Tailwind 4 turns class names into utilities. Avoid names such as `row-2`, `ring` or `block`. A unit test guards this.
- **Form labels in tests:** React writes a textarea's value as text inside its label, so locate textareas and selects by role and name rather than `getByLabel`.

- **Finance UI timing:** forms default the bank account and subscription category once the chart loads, and finance views never render another view's data while loading. Keep that pattern when adding views.

## Next

Founder review of this checkpoint, Phases 5 and 6, and the final refinements. Before production, each founder needs individual activation and MFA. The accountant and finance founder must confirm the statutory profile, tax policy, cutover and reconciled openings. Hosting and the website owner must supply the outstanding operating evidence. Deployment requires separate authorization. [Open requirements](docs/RELEASE_CORRECTIONS_REPORT.md#external-requirements)
