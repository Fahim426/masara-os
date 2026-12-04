# MASARA OS project rules

MASARA OS is Masara AI's private, single-company ERP. Phases 1 to 3 are approved. Phase 4 is approved locally. Phases 5 and 6 (quotations, invoices, payments, reports and integration) and the final refinements before Phase 7 ([report](docs/FINAL_REFINEMENTS_REPORT.md)) are implemented locally and awaiting founder review. See the [local runbook](README.md), [project status](PROJECT_STATUS.md) and the phase reports ([Phase 1](docs/archive/reports/PHASE_1_COMPLETION.md), [Phase 2](docs/archive/reports/PHASE_2_COMPLETION.md), [Phase 3](docs/archive/reports/PHASE_3_COMPLETION.md), [Phase 4](docs/archive/reports/PHASE_4_COMPLETION.md), [Phase 5](docs/archive/reports/PHASE_5_COMPLETION.md), [Phase 6](docs/archive/reports/PHASE_6_COMPLETION.md)) for the running system. The [product requirements](docs/PRODUCT_REQUIREMENTS.md) and [phase gates](docs/IMPLEMENTATION_ROADMAP.md) describe the wider design. Later phases and production require separate authorization.

## Boundaries

- Preserve the public website and APIs. Scope the ERP browser app to `/admin/*` and API to `/api/erp/v1/*`. Use independent schema, credentials, private files and backups. Verify hosting and route ownership before choosing a production topology.
- Build a modular monolith with React, TypeScript, Vite, Tailwind, shadcn/ui, Recharts, FastAPI, SQLAlchemy, Alembic and MySQL InnoDB. Use Compose locally, a verified compatible edge and a locally validated PDF renderer. Keep synchronous module calls inside one unit of work where consistency requires it.
- V1 manages CRM, quotations, project delivery, billing, accounting, reporting, private documents and notifications. Preserve standard equity accounts. Payroll, inventory, dedicated founder investments and shareholder management are outside V1.
- Work locally with synthetic data first. Never introduce real production credentials, customer records or database dumps into the repository. Do not install dependencies, deploy or modify the public site as part of planning.

## Financial and permission invariants

- Provision individual accounts, disable public signup and default to least privilege. All four founders read company finances. Exactly one designated active founder may approve, issue, post, reconcile, reverse or change official financial records/settings. Other founders may submit claims and prepare quotation drafts.
- Admin is an independent capability. Protect founder recovery details, role changes and finance succession against administrative self-promotion. Enforce action, state and object scope in the backend, including lists, search, reports, exports, jobs and file downloads.
- Use AED, Decimal/DECIMAL and explicit rounding with snapshotted tax treatment. Derive balances and dashboard figures from authoritative records. Require approved tax policy, statutory details and opening balances before official production use.
- Post one balanced journal per financial event through the protected gateway in a single ACID transaction with source updates, allocations, idempotency, audit and job intent. Require unique business references, stable lock order and bounded whole-transaction retry. Never treat frontend checks as financial controls.
- Preserve all issued snapshots and posted records. Make corrections with credit notes, compensating settlements and open-period reversals. Closed periods are immutable. Keep bank reconciliation and cash receipt distinct from revenue recognition.
- Files are private, authorized by their parent and verified before access. Retain immutable original evidence. The scheduler and renderer have no authority to post.

## Design, changes and verification

- Use original assets from the nested `masara-ai-brand-kit-reference` directory, with its documented logo sizes, clear space, typography and colors. Keep master assets read-only. Reuse shared accessible components and the full-height dark sidebar shell and business-overview dashboard composition in [UI/UX design](docs/UI_UX_DESIGN.md). Provide both themes, responsive layouts and loading/empty/error/success states. Label demonstration data and planned features; never present a planned control as working.
- Follow [database design](docs/DATABASE_DESIGN.md), [accounting rules](docs/ACCOUNTING_DESIGN.md), [permission matrix](docs/RBAC_MATRIX.md) and [API contract](docs/API_DESIGN.md) together. When an approved change alters an invariant, update all affected specifications, migrations and verification cases in that change.
- Exercise financial and concurrency behavior on actual InnoDB. Use Pytest, Vitest and Playwright at their planned boundaries. Validate PDF/XLSX amounts and branding, negative permission cases, public-route isolation and recovery before release. Keep dated approval and test evidence for each phase.
- Escalate unresolved business choices to the named decision owner in the requirements. Never infer tax registration, hosting capabilities, finance-holder identity or font licensing from a mockup or filename.

## Founder decisions for local Phase 2

AED is the base currency. Use existing infrastructure where capacity permits, targeting zero additional software and hosting cost. All four founders manage CRM. Each dashboard shows that founder’s leads and reminders alongside company pipeline totals. Detect duplicate opportunities, retain ownership and stage history, and allow audited overrides for separate work. Keep an exportable record of activity, including client enquiries, meetings, decisions, action items and follow-ups.

Future quotations use manually entered services, descriptions and prices. There is no service catalogue. Later phases cover expenses submitted for finance approval, subscriptions and renewals, internal meetings and personal reminders, project profitability and reporting. Dedicated founder investment management is excluded.

| Future production identity | Financial authority |
|---|---|
| shahin@masaraai.com | Designated finance founder |
| fahim@masaraai.com | Founder, financial read-only |
| abner@masaraai.com | Founder, financial read-only |
| hafiz@masaraai.com | Founder, financial read-only |

Technical administration confers no financial editing authority. The four identities above are the only active accounts in the development database (migration 0008 added `users.title` and `users.password_initial`). No founder holds a technical administrator flag or designation. The shared initial password kept in `.local/private/founder-initial-password.txt` opens no session. Each founder activates with an individual custodian-issued code, then enrols MFA. Production preflight checks all four activations, MFA, administrator flags and the designated seat holder. Synthetic accounts (Nora, Amir, Leila, Omar) exist only in the isolated test schema. Retired accounts stay inactive with their records, assignments and audit history preserved.

Documents (quotations, invoices, receipts, credit notes) use the DM Sans family (SIL OFL, files and licence in `backend/assets/fonts/dm-sans`), embedded in every PDF. The Documents module is a read-only index over each source's own permissions.

## Approved product scope (recorded December 2026)

Approved: personalized founder dashboards, lead ownership, duplicate lead detection, expense requests with finance approval, subscription and renewal management, internal meeting notes and action items, a unified client activity timeline, personal reminders, project profitability, data exports, complete activity and audit history, secure password management, two-factor authentication readiness, and encrypted backups with recovery testing.

Excluded: service catalogue, founder investment management, payroll and HR, inventory, procurement, native mobile applications and paid AI integrations. Quotations use manually entered service descriptions and prices.

Sidebar modules: Overview, CRM & Sales, Quotations, Projects, My Workspace, Invoices, Finance, Subscriptions & Renewals, Documents, Reports & Analytics, Settings. Subscriptions & Renewals keeps estimated recurring costs separate from confirmed transactions. Scheduled renewals never create expenses or postings automatically. Payments need finance approval and the accounting gateway.

Estimated pipeline values and project budgets are never revenue or expenses. Timezone is Asia/Dubai.
