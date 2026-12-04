# ERP HTTP contract

Base all routes below at `/api/erp/v1/` on the ERP origin. Paths in braces are parameters. Commas or alternatives in a table cell abbreviate distinct routes. An action always names the kind of business transition. The server maps each method and route to one capability and an object-scope predicate. Use the [permission matrix](RBAC_MATRIX.md) for complete scope.

## Common wire behavior

- JSON dates use `YYYY-MM-DD`, timestamps use UTC ISO 8601, amounts/rates use decimal strings and currency uses `AED`. Responses carry opaque public IDs. Server-calculated totals, membership, posted state and actor fields cannot be assigned through generic payloads.
- GET is read-only. Authenticated writes require a session, same-origin validation and an `X-CSRF-Token` header. Pre-session login, activation and reset use a short-lived browser challenge and origin checks. Session tokens never appear in JSON.
- POST commands that create durable business effects require `Idempotency-Key`. Persist the authorized actor, operation, key and canonical input hash. Re-authenticate and reauthorize every replay. Same successful request returns existing resource/result. A changed payload with the same key returns 409. Domain references also enforce business uniqueness when keys differ.
- Editable representations return an ETag. PATCH and transitions from an editable revision require `If-Match`. A stale edit returns 412 with refresh instructions. Missing required precondition returns 428. Source state, seat and period are always checked inside the transaction.
- Collections use a bounded `limit` (proposed default 25, maximum 100), stable opaque cursor, allowlisted sort/filter and an ID tie-breaker. Dates, owner, project, status and snapshot filters are route-specific. Totals and counts use the same authority predicate as page results.
- 200 read/update/replay, 201 creation, 202 queued artifact/reset request, 204 logout/revocation. 401 needs authentication, 403 lacks capability, 404 unknown/out-of-scope, 409 state/period/duplicate conflict, 413 oversized upload, 422 invalid fields, 429 limited, 503 unavailable. Provide a stable error code, safe message, field errors where appropriate and request ID. Never return SQL, stack traces, bank secrets or file paths.
- Published IDs are only issued by the server. There is no general delete endpoint for issued documents, ledger, settlements, audit or closed periods.

## Identity, dashboard and administration

| Method | Path | Intent and caller |
|---|---|---|
| GET | `auth/challenge` | Short-lived anonymous CSRF/login challenge, no account disclosure. |
| POST | `auth/login`, `auth/logout` | Rotate/create or revoke session. Reserved intermediate MFA challenge state cannot access ERP resources. |
| POST | `auth/activate`, `auth/password-reset/request`, `auth/password-reset/confirm` | Token + new password where applicable. Public request always returns generic 202. |
| GET / PATCH | `me` | Read profile and capabilities, edit own display/preferences only. |
| POST | `me/change-password` | Check current credential, rotate auth epoch and sessions. |
| GET / DELETE | `me/sessions` (GET), `me/sessions/{id}` (DELETE) | Inspect/revoke own device sessions. |
| GET / POST | `admin/users` | Admin list/provision ordinary employees. |
| GET / PATCH | `admin/users/{id}` | Allowed employee metadata and active state only. Protect founder identity. |
| POST | `admin/users/{id}/revoke-sessions`, `admin/users/{id}/resend-activation` | Administrative revocation or resend to verified ordinary identity. |
| GET | `admin/audit`, `activity` | Sanitized security log for admin or scoped business timeline. |
| GET | `dashboard?month=…`, `search?q=…` | Return only permitted cards/results with reporting cutoff, drill filters and scope. |

## CRM, sales and delivery

| Method | Path | Behavior |
|---|---|---|
| GET / POST | `enquiries`, `leads`, `parties` | Scoped intake, lead or client creation. Supplier/payment-related fields are finance controlled. |
| GET / PATCH | `enquiries/{id}`, `leads/{id}`, `parties/{id}` | Allowlist ordinary fields. Founder may assign ownership. Commands manage outcomes. |
| GET / POST | `parties/{id}/contacts`, `leads/{id}/activities`, `leads/{id}/followups` | Scoped contacts, dated meetings/notes, reminders. |
| PATCH | `contacts/{id}`, `followups/{id}` | Update contact or reschedule/complete/cancel follow-up. |
| GET | `followups`, `crm/pipeline` | Owner and due-date work list, scoped pipeline aggregates. |
| POST | `leads/{id}/move`, `leads/{id}/convert`, `leads/{id}/lose` | Stage transition, link/create verified client/contact or record loss reason. |
| GET / POST | `quotes`, `quotes/{id}/revisions` | Founder list/create family, inspect or copy into next draft. |
| GET / PATCH | `quote-revisions/{id}` | Whole versioned draft including ordered lines, terms and stage allocations. GET applies document scope. |
| POST | `quote-revisions/{id}/preview`, `quote-revisions/{id}/issue` | Server-calculated draft preview or finance-issued numbered offer. |
| POST | `quote-revisions/{id}/accept`, `quote-revisions/{id}/reject` | Finance records customer decision with evidence and date. |
| POST | `quote-revisions/{id}/create-project`, `billing-stages/{id}/create-invoice` | Founder converts accepted revision once. Seat prepares one stage invoice. |
| GET / POST | `projects` | List accessible projects, founder creates manual project. |
| GET / PATCH | `projects/{id}` | Scoped read, founder edits project, lifecycle and lead with checks. |
| GET / PUT | `projects/{id}/members` | Founder replaces assignment set with version check. Member roster read within scope. |
| GET / POST | `projects/{id}/milestones`, `projects/{id}/tasks` | Project-scoped lists and creation, milestone maintenance by founder. |
| PATCH | `milestones/{id}`, `tasks/{id}` | Validate assignment, dates and version. |
| POST | `tasks/{id}/move`, `tasks/{id}/comments` | Reorder/transition task atomically or append comment. GET comments on same collection. |
| GET / PUT | `projects/{id}/daily-updates` (GET), `projects/{id}/daily-updates/me/{date}` (PUT) | Weekly/date view or upsert personal daily update. |
| GET / POST / PATCH | `projects/{id}/time-entries` (list/create), `time-entries/{id}` (edit) | Own optional time recording, role-scoped reads. |

## Billing and accounts

Financial write routes below require the seat except for claim creation/submission and claimant edits. Founder reads include the company. Employee reads of claims are restricted to their own.

| Method | Path | Behavior |
|---|---|---|
| GET / POST / PATCH | `expense-requests` (list/create), `expense-requests/{id}` (get/edit draft) | Attach evidence, category, payee and project. |
| POST | `expense-requests/{id}/{action}` | Supported actions are submit, return, reject, approve and record. Record creates one related bill/expense. |
| GET / POST / PATCH | `accounts/recurring-rules`, `accounts/categories`, `accounts/chart` | List/create and edit at `/{id}`, preserving historical mappings. |
| GET / POST | `accounts/policies`, `accounts/periods` | Version finance/tax/series setup or define fiscal periods. POST `accounts/policies/{id}/activate` validates effective dates and approval. |
| GET / POST | `invoices`, `credit-notes`, `payments`, `bills`, `expenses`, `journals` | List or create typed drafts. Payment subtypes include receipt, supplier payout and refund. Journal subtypes include opening, transfer, recognition and manual adjustment. |
| GET / PATCH | `{collection}/{id}` for preceding six collections | Fetch typed detail or edit draft. Type must match URL. GET `journals/{id}` includes posted lines/source when posted. |
| POST | `invoices/{id}/issue`, `credit-notes/{id}/issue` | Number, freeze and post official document atomically. |
| POST | `payments/{id}/post`, `bills/{id}/post`, `expenses/{id}/post`, `journals/{id}/post` | Post using kind-specific validation and generate applicable receipt. |
| POST | `financial-events/{id}/void-draft`, `financial-events/{id}/reverse` | Void unused draft or reverse eligible posted event with reason/date. Issued invoice corrections use referenced credit notes. |
| GET / POST | `accounts/settlements` | Inspect/apply allocations. POST `accounts/settlements/{id}/reverse` creates an open-period compensation. |
| GET | `accounts/open-items`, `accounts/ledger`, `accounts/transactions`, `accounts/cash` | AR/AP aging, ledger lookup, transaction feed and bank/cash views. |
| GET / POST | `accounts/bank-statements` | List or import staged statement with stable identity, balances, file and line checks. |
| GET / POST | `accounts/bank-statements/{id}/matches` | Read/create exact-sum match groups. POST `accounts/bank-matches/{id}/correct` records adjustment with trace. |
| POST | `accounts/bank-statements/{id}/finalize`, `accounts/periods/{id}/close` | Lock, validate required checks and return dated reconciliation/close evidence. |

**Example payment.** Seat creates a receipt draft with party, bank account, stable bank reference, effective date and `"amount":"4000.00"`. It posts via `POST payments/{id}/post` with version, key and a payload containing `"allocations":[{"invoice_id":"inv_example","amount":"4000.00"}]`. Resolve invoice IDs to same-party AR debit lines under lock. A successful response gives the event ID, journal ID, receipt number, `"invoice_remaining":"6500.00"` on that allocation and a pending document reference. A replay returns the same result. A conflicting second post never inserts another journal.

## Reporting, documents and notifications

| Method | Path | Behavior |
|---|---|---|
| GET | `reports/{kind}` | Work-daily, work-weekly, finance-monthly, sales-conversion, lead-performance, outstanding-invoices, expense-breakdown, project-profitability, general-ledger, trial-balance, profit-and-loss, balance-sheet, cash-flow. Include period/as-of, company timezone, filters, totals, and scope. GET reads the current authorized result or a previously created snapshot. |
| POST | `reports/{kind}/snapshots` | Freeze a bounded, scoped dataset for exportable preview under one consistent read. Return the preview, cutoff, requester-bound opaque token and expiry. Later pages and exports use the token. |
| POST / GET | `exports` (create), `exports/{id}` (status) | Request PDF/XLSX with report snapshot token and format. Reauthorize scope. Expired snapshot prompts refresh. Return job and private file ID when ready. |
| GET / POST | `documents` | List by authorized parent or upload multipart content to quarantine. Validate exactly one parent and purpose. |
| GET | `documents/{id}`, `documents/{id}/download` | Authorized metadata/status or private bytes with safe filename and cache policy. |
| POST | `documents/render` | Queue/retry allowed artifact from frozen source, kind, locale and template version. |
| GET | `notifications` | Actor's notification list and unread count only. |
| POST | `notifications/{id}/read` | Owner marks own item read, idempotent. |

Exhaustively map operations to policy tests when generating the local OpenAPI contract. Production docs, metrics, readiness and migration controls stay operator-private and outside the public API surface.

## Implemented local CRM contract

Paths below use `/api/erp/v1/crm/`. All four local founders have company-wide CRM access. The existing session, exact origin and CSRF rules apply. Creation commands require a UUID `Idempotency-Key`. Lead and client edits carry a version. Meeting and enquiry detail responses include a revision to send in `If-Match` on edit. Conflicts return HTTP 409. UTC timestamps include their offset. Dubai calendar deadlines use ISO dates.

| Resource | Operations |
|---|---|
| `overview`, `search`, `duplicates` | Read metrics, search records, review matching opportunities |
| `leads`, `leads/{id}`, `leads/{id}/convert` | Create, list, read, patch details/stage/owner/archive or atomically convert |
| `clients`, `clients/{id}`, `clients/{id}/contacts` | Create, list, read profile, edit, add contact and designate the primary |
| `enquiries`, `enquiries/{id}`, `meetings`, `meetings/{id}` | Create and revise enquiries or meeting records. Enquiries have a list, and profiles include linked meetings |
| `followups`, `followups/{id}`, `communications` | Schedule, list by owner/due state, complete/reopen, record communications |
| `files`, `files/{id}`, `leads.csv` | Authenticated private upload/download and filtered, formula-protected CSV |
| `overview?days=7\|30\|90\|365` | Period-aware metrics computed from MySQL, see the [CRM metrics](#crm-metrics) |
| `duplicates` | Possible duplicate leads (blocking unless a reason is given) and existing clients with matching name, email or phone (informational) |
| `activity`, `activity.csv`, `clients.csv` | Paged company activity with actor and record names, and formula-protected exports of the activity record and client directory |

`/api/erp/v1/dashboard?days=` returns the same CRM overview, live `delivery` figures (Phase 3) and, since Phase 4, live finance figures from posted journals (`finance`, plus `revenue`, `expenses`, `profit`, `outstanding` and `trend` for the current month; `demo` is false). Follow-up lists include the linked lead/client and owner names. Stage-change events store `{from, to, reason}`.

Collections accept `page` and `size` (maximum 100). The lead list and export share filters. CRM writes and their audit events commit together. The lock serializes sales commands for this four-founder local workload.

## Implemented local projects contract (Phase 3)

Paths below use `/api/erp/v1/projects`. The CRM rules apply unchanged: founder-only access, session, exact origin and CSRF, a UUID `Idempotency-Key` on creates, a `version` on project and task edits (HTTP 409 when stale) and one serialized write lock. Writes and their `project_events` rows commit together. Archived projects refuse writes. Metric definitions are in [Project metrics](#project-metrics).

| Resource | Operations |
|---|---|
| `""`, `/{id}`, `/projects.csv` | List (status or `open`, owner, client, member, `q`, archived, paging), create, read the profile (members, milestones, status counts, meetings, files, timeline, profitability preparation, time by member), patch (fields, status, archive) and export |
| `/{id}/members`, `/{id}/members/{user}` | Add a founder; remove one (refused for the lead or anyone with open tasks) |
| `/{id}/milestones`, `/milestones/{id}` | Add; rename, re-date, complete or reopen |
| `/tasks`, `/tasks/{id}`, `/tasks/{id}/comments`, `/tasks.csv` | List (project, assignee, status, state `open\|overdue\|today\|week\|done\|all`, `q`, `top`, up to 300 per page), create (subtasks one level deep; assignee must be a member), read with subtasks, comments and files, patch, comment, export |
| `/files?project_id&task_id`, `/files/{id}` | Private upload (same type, size, signature and scan rules as CRM) and download |
| `/updates?day`, `/updates/mine`, `PUT /updates/{day}` | Team updates for a day, your recent updates, upsert yours for today or yesterday |
| `/time?week`, `POST /time`, `DELETE /time/{id}` | Your week's entries; log minutes for a project you belong to (today back to 30 days); remove your own |
| `/activity`, `/overview`, `/search?q` | Paged delivery history, your workspace figures and reminders, project and task search |
| `/reports/weekly?start`, `/reports/weekly.csv` | Per-founder and per-project figures for a Monday-to-Sunday week, and its export |

CRM meetings accept an optional `project_id` for internal meetings. Planned budgets are returned as planning data only and never contribute to revenue, expense or profit figures.

## Implemented local finance contract (Phase 4)

Paths below use `/api/erp/v1/finance`. Every route needs a founder session. Writes also need the exact origin, CSRF and, for creates and commands, a UUID `Idempotency-Key`. Edits carry a `version`. Amounts are decimal strings with at most two places. Posting, approving, recording, reversing, reconciling, closing periods and editing the chart, categories or subscriptions need the finance seat (HTTP 403 otherwise). Other founders read everything and may create, edit, submit and withdraw their own expense requests and request renewal payments.

| Resource | Operations |
|---|---|
| `/accounts`, `/categories`, `/counterparties`, `/periods` | Chart with balances (create; edit names and activation; classification freezes after the first posting), expense categories, customers, suppliers and claimants, monthly periods |
| `/transactions/{income\|expense\|receipt\|payment\|transfer\|journal\|opening\|advance-recognition}` | Post one business event (201 with `id` and `number`) |
| `/events`, `/events.csv`, `/events/{id}`, `/events/{id}/reverse`, `/events/{id}/files` | List and filter, export, detail (lines, allocations, prepaid schedule, files), reverse with a dated reason, attach evidence |
| `/open-items?control=`, `/settlements`, `/settlements/{id}/reverse`, `/advances`, `/prepaid`, `/prepaid/{id}/recognize` | Open receivables and payables, allocate and release, unearned advances, prepaid schedules and monthly recognition |
| `/requests`, `/requests/{id}`, `/requests/{id}/{submit\|withdraw\|approve\|reject\|return\|record}`, `/requests/{id}/files` | Expense request workflow and receipts |
| `/statements`, `/statements/{id}`, `/statements/{id}/matches`, `/matches/{id}/release`, `/statements/{id}/finalize` | Bank statement import and reconciliation |
| `/periods/{id}/close` | Close the earliest open month after checks |
| `/reports/{kind}`, `/reports/{kind}.csv` | `trial-balance`, `profit-and-loss`, `balance-sheet`, `cash-flow`, `general-ledger`, `aging-receivables`, `aging-payables`, `expense-breakdown`, `project-profitability` |
| `/subscriptions`, `/subscriptions/{id}`, `/subscriptions/{id}/renew`, `/subscriptions/{id}/request-payment`, `/subscriptions.csv` | Register, estimates and 30/15/7/1-day reminders; renewing only advances the date |
| `/overview`, `/alerts`, `/search?q`, `/files/{id}` | Finance overview, bell items, search, private file download |

Errors: 422 for invalid input or an unbalanced journal, 409 for a closed period, duplicate reference, stale version or blocked reversal. Phase 5 documents will post through the same gateway using the reserved `finance_events.source_type` / `source_id` key.


## Phase 5 and 6 addendum

`/api/erp/v1/billing`: `profile`, `documents` (list, detail, `preview.html`, `pdf`), `preview/{kind}`, `quotations` (create, edit, issue, accept, reject, revise), `invoices` (create, edit, issue, void), `payments` (create, list, reverse), `credit-notes` (create, apply, refund), `plan/{id}`, `customers/{id}/advance`. Commands carry `Idempotency-Key`; draft edits use version checks. `/api/erp/v1/reports`: `catalog`, `run/{key}`, `export/{key}?format=csv|xlsx|pdf`, `timeline`, `home`, `notifications`, `search`. All amounts are decimal strings.

## Final refinements addendum

`POST /api/erp/v1/me/password` `{current, password}` changes the signed-in user's password (CSRF, rate limited). `GET /api/erp/v1/documents-hub?source=billing|crm|project|finance&q&start&end&page&size` returns `{items, total, page, size, counts}`; each item has `source`, `name`, `kind`, `parent {label, href}`, `download`, `open`, `date`, `size`, `by`. It lists metadata only; downloads go through the owning module's endpoint and permissions. Client, lead, project and accepted-quotation pickers use the owners' list endpoints with `q`, `page` and `size=20`. Company profile validation now checks email, website, IBAN (including check digits), SWIFT and distinct document prefixes.

## Opening reconciliation

`GET /api/erp/v1/finance/opening-review` returns the current profile version, last opening change, zero-opening status and approval status. The finance founder submits the reviewed `profile_version`, `last_opening_change`, `zero_opening`, `tax_treatment` (`no_vat_charged`) and a nonempty `evidence` reference to `POST` on the same path. The command requires CSRF, idempotency and recent authentication. Changed evidence inputs return 409. Finance events and their lines remain available to review the amounts.

## CRM metrics

All figures come from MySQL at request time. Periods are inclusive Dubai calendar dates, converted to half-open UTC instants. Archived leads are excluded everywhere.

| Metric | Definition |
|---|---|
| Open pipeline | Sum of opportunity estimates on leads in New, Contacted, Qualified, Discussion, Proposal or Negotiation. It is an estimate, never revenue. Leads without an estimate are counted separately as `missing_estimates`. |
| New leads | Leads created in the period. These form the cohort. |
| Conversion | Cohort leads now Won ÷ cohort leads. |
| Won / Lost in period | Leads whose `won_at` / `lost_at` falls in the period, with the won estimate total. |
| Win rate | Won ÷ (Won + Lost) across all unarchived leads. |
| Active | Leads in any open stage. |
| My follow-ups | Your open follow-ups that are overdue or due within the next 7 days. Company figures cover every founder. |
| Leads by source | Count per recorded source. Each lead has exactly one source. |
| Lead ownership | Per founder: open count, open estimate and wins. |

## Project metrics

| Figure | Definition |
|---|---|
| Progress | Done ÷ live (unarchived) tasks, subtasks included, rounded to a whole percent. With no tasks, completed ÷ total milestones. A *Completed* project is 100 %. |
| Health | *Completed*, *Cancelled* or *On hold* when the status says so. Otherwise *Overdue* when the deadline has passed, *At risk* when any task is overdue or the deadline is within seven days and progress is below 75 %, else *On track*. |
| Active projects | Unarchived projects with status Planning, Active or On hold. |
| Open / overdue tasks | Live tasks not Done; overdue means a deadline before today (Asia/Dubai). |
| Completed this week | Tasks whose completion time falls Monday 00:00 to Sunday 24:00, Dubai time. |
| Hours | Sum of logged minutes ÷ 60. *Effort used* is logged ÷ estimated hours. |
| Daily updates expected | One per founder for each weekday (Monday to Friday) of the week up to today. |
| Planned budget | A planning figure only. It is never counted as revenue, cost or profit. Profitability uses posted revenue and expenses. |
