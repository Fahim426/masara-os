# MASARA OS · Project status

**Updated 3 December 2026.** Local development only. Nothing is deployed.

| Phase | State | Evidence |
|---|---|---|
| 0 · Architecture | Complete | [Planning pack](docs/PRODUCT_REQUIREMENTS.md) |
| 1 · Private foundation | Complete | [Phase 1 report](docs/PHASE_1_COMPLETION.md) |
| 2 · CRM, sales and redesigned shell | Complete and verified | [Phase 2 report](docs/PHASE_2_COMPLETION.md) |
| 3 · Projects and team management | Complete and verified. Awaiting founder review | [Phase 3 report](docs/PHASE_3_COMPLETION.md) |

## Last checkpoint

Phase 3 is verified and committed as a local Git checkpoint. Work stops here for founder review.

- **Migration:** `0005_projects` (additive) was applied to the development and test schemas after pre-migration dumps in `.local/backups/*-pre0005-*.sql`.
- **Automated tests:** Pytest 67, Vitest 17 and Playwright 9, all passing. TypeScript, ESLint and the Vite build also pass.
- **Persistence:** the development API was restarted on the Phase 3 build. Development data is unchanged (4 users, 6 leads, 17 CRM events, AED 154,900 pipeline) and has no projects yet.
- **Visual review:** screenshots are in `docs/screenshots/phase3`. Defects found in review were fixed; the report lists them.
- **Correction:** the Phase 2 report now states that uploads are scanned with Microsoft Defender.

## Operating notes

- The private files in `.local/private` are readable by the workspace account. Commands that touch them may need to run outside the agent sandbox.
- **Starting the development API:**
  - Use `scripts/start.ps1`.
  - Alternatively, set `MASARA_ENV=development` and run `scripts/serve.py`. To stop it, create the file `.local/development.stop`.
  - `scripts/local.py migrate` upgrades both schemas and reapplies grants without resetting the private-folder ACL.
- **The test server serves `frontend/dist`.** Run `npm run build` before browser tests after editing UI sources.
- **Running one browser spec:** run `scripts/browser_tests.py <spec>` from `frontend`. The full suite re-captures the Phase 2 screenshots; restore them with `git checkout -- docs/screenshots/phase2` if Phase 2 evidence should stay as reviewed.
- **Tailwind class names:** Tailwind 4 turns class names into utilities. Avoid names such as `row-2`, `ring` or `block`. A unit test guards this.
- **Form labels in tests:** React writes a textarea's value as text inside its label, so locate textareas and selects by role and name rather than `getByLabel`.

## Next

The quotations increment and Phase 4 (finance kernel), per the [roadmap](docs/IMPLEMENTATION_ROADMAP.md), need separate founder approval. Open items carried forward are in the Phase 3 report's limitations.
