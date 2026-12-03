# MASARA OS · Project status

**Updated 3 December 2026 (pre-production cleanup complete locally).** Local development only. Nothing is deployed.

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

## Last checkpoint

**Pre-production cleanup complete (Git checkpoint recorded in the cleanup report's commit).** Stop here for founder review; do not start Phase 7 or deploy.

- **Done:** documentation archived (phase reports and reviewed screenshots now in `docs/archive`, indexed by `docs/README.md`); browser captures write to the git-ignored `.local/screenshots`; dead code and a tracked build artefact removed; mobile Documents list is now a card layout; CRM attachments are dated from their audited attach event so date filters include them; secrets and Git history reviewed (no exposed credentials); about 480 MB of regenerable npm cache and temporary logs removed. Details and remaining risks: [cleanup report](docs/CLEANUP_REPORT.md).
- **Unchanged:** migrations 0001 to 0008, accounting rules, all tests, the brand kit, database records, `.local/private` and all database backups. The four founder accounts still hold the shared initial password; `scripts/preflight.py` fails until each changes it.
- **Verification:** see the cleanup report (Pytest, Vitest, Playwright, TypeScript, ESLint, build; run sequentially).

## History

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

Founder review of Phases 5 and 6 and the final refinements. Before real use each founder sets a unique password, and the finance founder enters company and bank details in Settings, chooses a cutover date, posts opening balances and decides the VAT policy. Phase 7 needs separate approval. Open items are in the Phase 4, 5 and 6 reports' limitations.
