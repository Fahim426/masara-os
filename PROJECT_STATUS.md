# MASARA OS · Project status

**Updated 3 December 2026.** Local development only. Nothing is deployed.

| Phase | State | Evidence |
|---|---|---|
| 0 · Architecture | Complete | [Planning pack](docs/PRODUCT_REQUIREMENTS.md) |
| 1 · Private foundation | Complete | [Phase 1 report](docs/PHASE_1_COMPLETION.md) |
| 2 · CRM, sales and redesigned shell | Complete and verified | [Phase 2 report](docs/PHASE_2_COMPLETION.md) |
| 3 · Projects and team management | Complete, verified and approved (checkpoint ed86407) | [Phase 3 report](docs/PHASE_3_COMPLETION.md) |
| 4 · Accounting, expenses, subscriptions and renewals | Complete and verified locally · awaiting founder review | [Phase 4 report](docs/PHASE_4_COMPLETION.md) |

## Last checkpoint

**Phase 4 complete (Git checkpoint "Phase 4: accounting, expenses, subscriptions and renewals").** Stop here for founder review before Phase 5.

- **Migration:** additive revision `0006_finance` applied to both schemas after dumps in `.local/backups/*-pre0006-20261203-063228.sql`. Downgrade and re-upgrade verified on the test schema.
- **Development data:** 4 users, 6 leads and 17 CRM events unchanged; the chart (21 accounts) and 12 categories are configuration; **no financial transactions** are seeded. The development API was restarted on the final build.
- **Verification:** Pytest 84, Vitest 22 and Playwright 11 passed (117 cases), run sequentially. TypeScript, ESLint and the Vite build pass. Worked AED reconciliations are in the report.
- **Screenshots:** [docs/screenshots/phase4](docs/screenshots/phase4/). Phase 2 and 3 captures were restored to their reviewed versions.

## Operating notes

- The private files in `.local/private` are readable by the workspace account. Commands that touch them may need to run outside the agent sandbox.
- **Starting the development API:**
  - Use `scripts/start.ps1`.
  - Alternatively, set `MASARA_ENV=development` and run `scripts/serve.py`. To stop it, create the file `.local/development.stop`.
  - `scripts/local.py migrate` upgrades both schemas and reapplies grants without resetting the private-folder ACL. It sets `log_bin_trust_function_creators` on the dedicated instance so the migration account can create the finance triggers.
- **The test server serves `frontend/dist`.** Run `npm run build` before browser tests after editing UI sources.
- **Running one browser spec:** run `scripts/browser_tests.py <spec>` from `frontend`. The runner empties the finance tables of the **test** schema first (`tests/ledger_reset.py` refuses any other schema), so `finance.spec.ts` sees deterministic FN numbers. The full suite re-captures the Phase 2 and 3 screenshots; restore them with `git checkout -- docs/screenshots/phase2 docs/screenshots/phase3` if earlier evidence should stay as reviewed.
- **Tailwind class names:** Tailwind 4 turns class names into utilities. Avoid names such as `row-2`, `ring` or `block`. A unit test guards this.
- **Form labels in tests:** React writes a textarea's value as text inside its label, so locate textareas and selects by role and name rather than `getByLabel`.

- **Finance UI timing:** forms default the bank account and subscription category once the chart loads, and finance views never render another view's data while loading. Keep that pattern when adding views.

## Next

Founder review of Phase 4. Phase 5 (quotations, invoices and payments) needs separate approval; it should post through the existing gateway using the reserved `finance_events.source_type` / `source_id` key. Before real use, the finance founder chooses a cutover date and posts opening balances, and the founders decide the VAT policy and confirm the fiscal year. Open items are in the Phase 4 report's limitations.
