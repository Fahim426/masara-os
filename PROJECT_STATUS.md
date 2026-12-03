# MASARA OS · Project status

**Updated 3 December 2026 (final refinements complete locally).** Local development only. Nothing is deployed.

| Phase | State | Evidence |
|---|---|---|
| 0 · Architecture | Complete | [Planning pack](docs/PRODUCT_REQUIREMENTS.md) |
| 1 · Private foundation | Complete | [Phase 1 report](docs/PHASE_1_COMPLETION.md) |
| 2 · CRM, sales and redesigned shell | Complete and verified | [Phase 2 report](docs/PHASE_2_COMPLETION.md) |
| 3 · Projects and team management | Complete, verified and approved (checkpoint ed86407) | [Phase 3 report](docs/PHASE_3_COMPLETION.md) |
| 4 · Accounting, expenses, subscriptions and renewals | Complete, verified and approved locally (checkpoint de65771) | [Phase 4 report](docs/PHASE_4_COMPLETION.md) |
| 5 · Quotations, invoices and payments | Complete and verified locally · awaiting founder review | [Phase 5 report](docs/PHASE_5_COMPLETION.md) |
| 6 · Reports and system integration | Complete and verified locally · awaiting founder review | [Phase 6 report](docs/PHASE_6_COMPLETION.md) |
| Final refinements before Phase 7 | Complete and verified locally · awaiting founder review | [Refinements report](docs/FINAL_REFINEMENTS_REPORT.md) |

## Last checkpoint

**Final refinements complete (Git checkpoint recorded below).** Stop here for founder review; do not start Phase 7 or deploy.

- **Founders:** four active accounts (Shahin finance seat; Fahim, Abner, Hafiz read-only finance), no admin flag, one shared initial password in `.local/private/founder-initial-password.txt` that each must change in Settings. `scripts/preflight.py` fails (expected) until they do. All other accounts are retired with history kept; synthetic accounts exist only in the test schema.
- **Migration 0008** (`users.title`, `users.password_initial`, `change_password`) applied to both schemas after dumps in `.local/backups/*-pre0008-refinements-*.sql`.
- **Done:** DM Sans in all documents and PDFs; searchable paginated pickers; central Documents module (`/documents-hub`); per-spec test isolation (`billing.spec.ts`); Linux-ready PDF renderer; company profile validation; placeholders removed.
- **Verification:** Pytest 111, Vitest 23, Playwright 12, TypeScript, ESLint and build pass, run sequentially. `scripts/verify_founders.py` passed live.
- **Operating notes:** the browser runner empties the test books before each spec file; `scripts/backup.py`, `onboard_founders.py`, `verify_founders.py` and `preflight.py` are documented in the README.

## Previous checkpoint (Phases 5 and 6)

**Phases 5 and 6 complete (Git checkpoint 75bdb80).**

- **Migration:** additive `0007_billing` applied to both schemas after dumps in `.local/backups/*-pre0007-*.sql`; downgrade and re-upgrade verified on the test schema.
- **Development data:** 4 users, 6 leads unchanged; no financial transactions or documents seeded. The company profile holds neutral defaults with no bank details; the finance founder enters real details in Settings.
- **Verification:** Pytest 101, Vitest 22, Playwright 12, TypeScript, ESLint and the production build pass, run sequentially. Screenshots in `docs/screenshots/phase5` and `phase6`; synthetic sample PDFs in `docs/samples`.
- **Operating notes added:** PDFs need Node, Playwright and Edge.

## Earlier checkpoint

**Phase 4 complete (Git checkpoint bb89955).** Stop here for founder review before Phase 5.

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

Founder review of Phases 5 and 6 and the final refinements. Before real use each founder sets a unique password, and the finance founder enters company and bank details in Settings, chooses a cutover date, posts opening balances and decides the VAT policy. Phase 7 needs separate approval. Open items are in the Phase 4, 5 and 6 reports' limitations.
