# MASARA OS · Project status

**Updated 3 December 2026.** Local development only. Nothing is deployed.

| Phase | State | Evidence |
|---|---|---|
| 0 · Architecture | Complete | [Planning pack](docs/PRODUCT_REQUIREMENTS.md) |
| 1 · Private foundation | Complete | [Phase 1 report](docs/PHASE_1_COMPLETION.md) |
| 2 · CRM, sales and redesigned shell | Complete and verified | [Phase 2 report](docs/PHASE_2_COMPLETION.md) |
| 3 · Projects and team management | Approved by the founders. In progress | — |

## Last checkpoint

Phase 2 is verified. The local Git repository was initialized at this checkpoint.

- **Migration:** `0004_crm_completion` was applied to the development and test schemas after pre-migration dumps in `.local/backups/`.
- **Automated tests:** Pytest 49, Vitest 17 and Playwright 7, all passing. TypeScript, ESLint and the Vite build also pass.
- **Persistence:** verified across API restarts (development schema: 4 users, 6 leads, 17 CRM events).
- **Visual review:** screenshots are in `docs/screenshots/phase2`. Defects found in review were fixed; the report lists them.

## Operating notes

- The private files in `.local/private` are readable by the workspace account. Commands that touch them may need to run outside the agent sandbox.
- **Starting the development API:**
  - Use `scripts/start.ps1`.
  - Alternatively, set `MASARA_ENV=development` and run `scripts/serve.py`. To stop it, create the file `.local/development.stop`.
- **Running one browser spec:** run `scripts/browser_tests.py <spec>` from `frontend`.
- **Tailwind class names:** Tailwind 4 turns class names into utilities. Avoid names such as `row-2`, `ring` or `block`. A unit test guards this.

## Next: Phase 3

These are the Phase 3 deliverables:

- Projects linked to clients and opportunities, with milestones, team members and tasks (subtasks, comments, Kanban).
- My Workspace, daily updates and optional time tracking.
- Weekly team report, project files, reminders and exports.
- The dashboard's project figures switch from demo data to real data.
- Migration 0005 (additive), with runtime grants added in `scripts/local.py`.
