# Database design

One ERP database, one legal entity, MySQL InnoDB, strict SQL mode and utf8mb4. This is a logical schema for migration review. Each box below maps to one planned table. A journal line is also the AR/AP open item when posted to a control account. This avoids a second authoritative table of invoice balances.

## Complete entity–relationship diagram

Each relationship reads as referenced parent → child. The edge label names the foreign-key role on the child. A circle means optional, a bar means one and a crow's foot means many. Roles pointing back to the same table distinguish a correction from its source. Typed immutable references in audit, jobs and notifications are described below the diagram.

```mermaid
erDiagram
    users
    users ||--o| finance_seat : holder
    users ||--o{ sessions : user
    users ||--o{ identity_tokens : user
    users |o--o{ finance_policies : approved_by
    finance_policies ||--o{ tax_codes : policy
    accounts |o--o{ tax_codes : input_account
    accounts |o--o{ tax_codes : output_account
    users |o--o{ audit_events : actor
    users ||--o{ command_keys : actor
    users |o--o{ jobs : requested_by
    users ||--o{ notifications : recipient
    users |o--o| parties : reimbursement_user
    parties ||--o{ contacts : party
    users ||--o{ enquiries : received_by
    leads |o--o{ enquiries : lead
    users ||--o{ leads : owner_acquisition
    users ||--o{ leads : owner
    parties |o--o{ leads : converted_party
    contacts |o--o{ leads : converted_contact
    leads ||--o{ lead_activities : lead
    users ||--o{ lead_activities : actor
    leads ||--o{ followups : lead
    users ||--o{ followups : owner
    parties ||--o{ quotes : client
    leads |o--o{ quotes : lead
    users ||--o{ quotes : owner
    quotes ||--o{ quote_revisions : quote
    finance_policies |o--o{ quote_revisions : policy
    users ||--o{ quote_revisions : prepared_by
    users |o--o{ quote_revisions : issued_by
    quote_revisions ||--o{ quote_lines : revision
    tax_codes |o--o{ quote_lines : tax_code
    quote_revisions ||--o{ billing_stages : revision
    billing_stages ||--o{ stage_lines : stage
    quote_lines ||--o{ stage_lines : quote_line
    parties ||--o{ projects : client
    users ||--o{ projects : lead
    quote_revisions |o--o| projects : origin_revision
    projects ||--o{ project_members : project
    users ||--o{ project_members : member
    projects ||--o{ milestones : project
    billing_stages |o--o{ milestones : stage
    projects ||--o{ tasks : project
    milestones |o--o{ tasks : milestone
    users |o--o{ tasks : assignee
    tasks ||--o{ task_comments : task
    users ||--o{ task_comments : author
    projects ||--o{ daily_updates : project
    users ||--o{ daily_updates : member
    projects ||--o{ time_entries : project
    users ||--o{ time_entries : member
    tasks |o--o{ time_entries : task
    accounts |o--o{ accounts : parent
    users |o--o{ periods : closed_by
    number_series
    accounts ||--o{ expense_categories : expense_account
    parties ||--o{ recurring_rules : payee
    expense_categories ||--o{ recurring_rules : category
    projects |o--o{ recurring_rules : project
    users ||--o{ recurring_rules : owner
    users ||--o{ expense_requests : claimant
    users |o--o{ expense_requests : decided_by
    parties ||--o{ expense_requests : payee
    expense_categories ||--o{ expense_requests : category
    projects |o--o{ expense_requests : project
    recurring_rules |o--o{ expense_requests : rule
    users ||--o{ finance_events : prepared_by
    users |o--o{ finance_events : posted_by
    parties |o--o{ finance_events : party
    projects |o--o{ finance_events : project
    finance_policies |o--o{ finance_events : policy
    billing_stages |o--o{ finance_events : stage
    expense_requests |o--o{ finance_events : request
    accounts |o--o{ finance_events : cash_account
    finance_events |o--o{ finance_events : related_event
    finance_events |o--o| finance_events : reverses
    finance_events ||--o{ finance_lines : event
    quote_lines |o--o{ finance_lines : source_quote_line
    finance_lines |o--o{ finance_lines : original_line
    accounts |o--o{ finance_lines : account
    parties |o--o{ finance_lines : party
    projects |o--o{ finance_lines : project
    tax_codes |o--o{ finance_lines : tax_code
    expense_categories |o--o{ finance_lines : category
    finance_events ||--o| journal_entries : event
    periods ||--o{ journal_entries : period
    users ||--o{ journal_entries : posted_by
    journal_entries ||--o{ journal_lines : entry
    accounts ||--o{ journal_lines : account
    parties |o--o{ journal_lines : party
    projects |o--o{ journal_lines : project
    expense_categories |o--o{ journal_lines : category
    finance_lines |o--o{ journal_lines : source_line
    journal_lines ||--o{ settlements : debit_item
    journal_lines ||--o{ settlements : credit_item
    settlements |o--o| settlements : reverses
    periods ||--o{ settlements : period
    users ||--o{ settlements : actor
    accounts ||--o{ bank_statements : bank_account
    users ||--o{ bank_statements : imported_by
    bank_statements ||--o{ bank_lines : statement
    accounts ||--o{ bank_lines : bank_account
    bank_statements ||--o{ recon_groups : statement
    periods ||--o{ recon_groups : period
    users ||--o{ recon_groups : created_by
    recon_groups |o--o| recon_groups : supersedes
    recon_groups ||--o{ recon_members : match_group
    bank_lines |o--o{ recon_members : bank_line
    journal_lines |o--o{ recon_members : cash_line
    users |o--o{ documents : uploaded_by
    parties |o--o{ documents : contract_party
    projects |o--o{ documents : project
    quote_revisions |o--o{ documents : quote_revision
    finance_events |o--o{ documents : finance_event
    expense_requests |o--o{ documents : expense_request
    bank_statements |o--o{ documents : statement
    users |o--o{ documents : export_owner
```

## Data dictionary

Every table has a stable primary key (proposed BIGINT, with separate opaque public identifiers for addressable resources), except explicit singleton/composite keys. Public identifiers still require authorization. Foreign keys have indexes and use RESTRICT on referenced financial/history rows. Add created_at and version on editable aggregates. Dates represent business dates. Timestamps use UTC with subsecond precision.

### Identity and configuration

| Table | Business fields and invariants | Foreign keys (role → table) |
|---|---|---|
| `users` | Login identity, normalized unique email, display name, password hash, active/invited/disabled state, founder or employee membership, independent admin flag, auth epoch, locale. Protect founder identity changes. | — |
| `finance_seat` | Singleton key constrained to 1, version, effective timestamp. Provision the sole row with a required active founder holder. Promotion and deactivation interlock. | `holder` → users |
| `sessions` | Unique opaque token digest, CSRF secret, auth epoch, authenticated level, issued/idle/absolute expiry, revoked_at, device label. | `user` → users |
| `identity_tokens` | Unique digest, purpose (activate/reset), auth epoch, expiry and consumed time. One-time atomic consumption. | `user` → users |
| `finance_policies` | Immutable version, effective date, timezone, legal identity/address, registration fields, tax display/rounding mode, numbering and recognition conventions. Draft until approved. Approval requires a designated actor and timestamp. Tax/identity snapshots freeze at issue. | `approved_by` → users (optional) |
| `tax_codes` | Policy-local unique code, effective rate DECIMAL(9,6), treatment, recoverable fraction, input/output mappings and disclosure label. Preserve historical versions. | `policy` → finance_policies, `input_account` → accounts (optional), `output_account` → accounts (optional) |
| `audit_events` | UTC instant, action, immutable actor label, target kind + stable ID, request ID, outcome, sanitized changed fields, reason. Logical target survives record lifecycle. | `actor` → users (optional) |
| `command_keys` | Actor, operation, unique client key, canonical payload hash, result identity/status and committed_at. Unique (actor,operation,key). | `actor` → users |
| `jobs` | Kind, unique logical key, minimal payload, recipient/scope or source reference, run time, lease expiry/token, attempts, state and result reference. Never store a clear reset token in ordinary job text. | `requested_by` → users (optional) |
| `notifications` | Recipient, unique (recipient,occurrence_key), due instant, read time, message kind and opaque source reference for scoped navigation. | `recipient` → users |

### CRM and commercial

| Table | Business fields and invariants | Foreign keys (role → table) |
|---|---|---|
| `parties` | Stable legal party identity, display/legal name, client/supplier flags, address, optional tax ID and canonical search key. Link a reimbursement payee to at most one user through a finance-verified unique mapping. Archive used parties. | `reimbursement_user` → users (optional) |
| `contacts` | Name, role, email, phone, preferred language and active flag. Dedupe within party on verified identity. | `party` → parties |
| `enquiries` | Intake source, received time, contact details, summary and external capture key when available. Multiple enquiries may attach to a lead. | `received_by` → users, `lead` → leads (optional) |
| `leads` | Title, source, estimated AED value, current stage, immutable acquisition owner, current owner, created/converted/lost dates and lost reason. A won lead links to a client and optionally a contact. | `owner_acquisition` → users, `owner` → users, `converted_party` → parties (optional), `converted_contact` → contacts (optional) |
| `lead_activities` | Append meeting/note, owner change, pipeline transition, conversion or loss with time, previous/new stage, actor, note and relevant identifiers. | `lead` → leads, `actor` → users |
| `followups` | Subject, due time, open/done/cancelled, completion time, recipient. Index (owner,state,due_at). | `lead` → leads, `owner` → users |
| `quotes` | Commercial family, version token, optional lead, customer and drafting owner. One public quotation number after first issue. | `client` → parties, `lead` → leads (optional), `owner` → users |
| `quote_revisions` | Unique (quote,revision_no), lifecycle state, issued/valid/decided dates, scope, payment terms, customer/seller snapshots, totals, decision evidence and immutable content digest after issue. | `quote` → quotes, `policy` → finance_policies (optional), `prepared_by` → users, `issued_by` → users (optional) |
| `quote_lines` | Unique (revision,line_no), description, quantity, rate, discount, tax treatment/rate snapshot, rounded net/tax/gross and display order. | `revision` → quote_revisions, `tax_code` → tax_codes (optional) |
| `billing_stages` | Unique (revision,sequence), label, basis (advance/milestone/final), trigger and due terms. Freeze offer schedule at issue. Only an accepted revision may supply a stage for billing. | `revision` → quote_revisions |
| `stage_lines` | Unique (stage,quote_line), allocated net/tax/gross. Require line and stage in same revision. Sum allocations per quote line exactly to its agreed totals. | `stage` → billing_stages, `quote_line` → quote_lines |

### Delivery

| Table | Business fields and invariants | Foreign keys (role → table) |
|---|---|---|
| `projects` | Unique project code, client, title, status, start/target dates, owner and optionally unique originating accepted revision. Manual projects allowed. | `client` → parties, `lead` → users, `origin_revision` → quote_revisions (optional) |
| `project_members` | Composite PK (project,user), project lead/member designation, active dates. Maintain one accountable lead consistent with project header. | `project` → projects, `member` → users |
| `milestones` | Project, title, due date, status, completed_at. Link to its commercial stage where applicable. | `project` → projects, `stage` → billing_stages (optional) |
| `tasks` | Project, optional milestone and assignee, title, state, rank, due/completed dates, integer version. Assignee must be active project member. | `project` → projects, `milestone` → milestones (optional), `assignee` → users (optional) |
| `task_comments` | Body, UTC timestamp and author. Scope and threads inherit task. | `task` → tasks, `author` → users |
| `daily_updates` | Unique (project,member,work_date), completed work, next plan, blockers, version and submission time. | `project` → projects, `member` → users |
| `time_entries` | Work date and positive minutes for optional time recording, note, project and optional task within project. Prevent overlapping intervals if start/end times are enabled. | `project` → projects, `member` → users, `task` → tasks (optional) |

### Accounting and billing

| Table | Business fields and invariants | Foreign keys (role → table) |
|---|---|---|
| `accounts` | Unique code, name, account type/normal side, control kind (AR/AP/cash/advance/tax/none), statement classification, active flag. Classification freezes on first posting. | `parent` → accounts (optional) |
| `periods` | Unique start/end, fiscal year key, status, closure time, control totals, close checklist and archive digest. Finance creates contiguous monthly periods under serialized calendar control. No overlapping periods. | `closed_by` → users (optional) |
| `number_series` | Unique (kind,fiscal_series), next numeric counter and prefix. Lock before allocating. Public number also has a unique business constraint. | — |
| `expense_categories` | Unique code, description and allowed expense account. Version/remove prospectively by creating a new mapping. | `expense_account` → accounts |
| `recurring_rules` | Payee, amount template, start/stop, next occurrence, cadence and active flag. Creates requests due for review. | `payee` → parties, `category` → expense_categories, `project` → projects (optional), `owner` → users |
| `expense_requests` | Claimant, payee, category, amount, evidence, requested date, project, decision/reason, optional rule and occurrence date. Unique (rule,occurrence_date) for generated requests. | `claimant` → users, `decided_by` → users (optional), `payee` → parties, `category` → expense_categories, `project` → projects (optional), `rule` → recurring_rules (optional) |
| `finance_events` | Document/transaction header. Kind, draft/posted/void-draft state, effective date, posted timestamp, number, stable business reference, currency, source identity, required bank/till account and verified transaction reference on payments, immutable customer/supplier, terms, due date, explanation, legal/tax snapshots, tax-point date and totals. One live or posted original per stage/request, regardless of prior void drafts, one formal reversal per original. Issue and post official invoices in the same transaction. | `prepared_by` → users, `posted_by` → users (optional), `party` → parties (optional), `project` → projects (optional), `policy` → finance_policies (optional), `stage` → billing_stages (optional), `request` → expense_requests (optional), `cash_account` → accounts (optional), `related_event` → finance_events (optional), `reverses` → finance_events (optional) |
| `finance_lines` | Unique (event,line_no). For commercial lines store description, quantity/rate, discounts, tax snapshot, rounded net/tax/gross, category and recognition target. For manual/opening/transfer input store designated debit/credit, account, party, project and cash-flow class as applicable. Credit lines reference original line and reversal quantities/amounts are capped. | `event` → finance_events, `source_quote_line` → quote_lines (optional), `original_line` → finance_lines (optional), `account` → accounts (optional), `party` → parties (optional), `project` → projects (optional), `tax_code` → tax_codes (optional), `category` → expense_categories (optional) |
| `journal_entries` | Unique source event, immutable effective date, posted time, reason and period. A formal reversal is a new event and entry. | `event` → finance_events, `period` → periods, `posted_by` → users |
| `journal_lines` | Unique (entry,line_no). Debit and credit, account, optional party/project/category and source line. On cash lines record cash-flow class. On AR/AP lines capture due date and item identity. Retain posting-time dimension labels/classifications needed for historical reports. | `entry` → journal_entries, `account` → accounts, `party` → parties (optional), `project` → projects (optional), `category` → expense_categories (optional), `source_line` → finance_lines (optional) |
| `settlements` | Positive amount, effective date, debit open item, credit open item, actor, unique business allocation key. A compensating row links the original settlement and has opposite effect. Immutable. Standalone allocation uses a command key and open period. | `debit_item` → journal_lines, `credit_item` → journal_lines, `reverses` → settlements (optional), `period` → periods, `actor` → users |
| `bank_statements` | Bank GL account, identifier, date interval, opening/closing amounts, file digest, import time and finalization status. Unique (account,statement_ref). | `bank_account` → accounts, `imported_by` → users |
| `bank_lines` | Statement sequence, value date, signed amount, bank reference and description. Unique (statement,sequence), plus unique (bank_account,feed_id) when available. Composite FK binds the bank account to its statement. | `statement` → bank_statements, `bank_account` → accounts |
| `recon_groups` | Bank account via statement, reconciliation date, creator, status, explanation, superseded group if corrected. Later corrections append a new group in an open period. Finalization freezes the original statement and its accepted matches as of that date. | `statement` → bank_statements, `period` → periods, `created_by` → users, `supersedes` → recon_groups (optional) |
| `recon_members` | Exactly one bank line or one journal cash line per member. Group matches can be many-to-many. Serialize per bank account and maintain a unique current reservation per line (nullable generated keys on active rows). Keep immutable dated match facts and derive old cutoffs from supersession dates. Current reservations may be released only when an approved correction commits. | `match_group` → recon_groups, `bank_line` → bank_lines (optional), `cash_line` → journal_lines (optional) |

### Private documents

| Table | Business fields and invariants | Foreign keys (role → table) |
|---|---|---|
| `documents` | Private immutable storage key, checksum, media type, size, purpose, scan state, version, created time, source content hash/template version where generated. Exactly one owning parent below. Export owner is its requesting user. Also persist required capability, frozen scope and filters. Unique artifact key per source version, kind, language and template release. | `uploaded_by` → users (optional), `contract_party` → parties (optional), `project` → projects (optional), `quote_revision` → quote_revisions (optional), `finance_event` → finance_events (optional), `expense_request` → expense_requests (optional), `statement` → bank_statements (optional), `export_owner` → users (optional) |

## Integrity beyond the ER diagram

| Invariant | Enforcement |
|---|---|
| Membership and official authority | Protected bootstrap creates four founder identities and one finance seat. Outside bootstrap, ordinary credentials cannot insert/delete seat rows or assign founder status. Lock the seat and recheck active holder inside finance commands. |
| One accepted revision per family | Lock the quote header for revision, issue, decision and conversion. Unique generated nullable accepted-family key, or equivalently constrained accepted pointer. Accept only the current issued, valid revision. Issued content is immutable. Decision and supersession metadata are audited transitions. |
| Cross-parent consistency | Use composite candidate keys/FKs for entity pairs such as task/project and stage/revision where practicable. Validate client, source, project, line and party relationships under the owning lock. Add negative tests for every redundant foreign key. |
| Money and precision | AED amounts DECIMAL(19,2), quantity/rate DECIMAL(19,4), percentages DECIMAL(9,6). Parse decimal strings. Check documented bounds before multiplication, round at the specified line boundary, validate totals and reject overflow. Keep signed cash movement separate from nonnegative document amounts. |
| Journal validity | Each line has exactly one strictly positive debit or credit and zero on the other side. Source entry is unique. At least two lines and exact equal sums are required to seal an entry. Use the protected posting gateway and database grants in [accounting design](ACCOUNTING_DESIGN.md). Row CHECK alone cannot enforce a sum over sibling rows. |
| Business uniqueness | Unique number per official series, unique generated stage/request keys for live drafts and posted events (NULL on void drafts), unique entry per event, unique reversal target. Enforce reference uniqueness on bank account + bank transaction identity, and supplier + external bill number for supplier bills. Use normalized required business keys for each applicable kind. Generated conditional keys or subtype-specific unique indexes enforce these in MySQL. |
| Settlement | Both lines must be posted, one debit and one credit on the same AR or AP control account and party. Lock in ascending line ID order, sum committed allocations and reversals, reject excess and validate dates and open period. See the accounting design for historical-date checks. |
| Calendar, numbering and close | Serialize period creation via the singleton control row or an equivalent dedicated calendar lock. Require one period per date and no overlap. Posting takes a current locking read of the applicable period before writing. Closing takes an exclusive lock on that same row. Lock series counters in the issuing transaction. |
| Immutable history | Restrict direct financial DML. Forbid changes to posted event content, lines, journals, settlements, signed snapshots and closed-period facts. Archive master data. Version policy/accounts prospectively or create successor accounts. Preserve frozen report dimensions and the original official PDF. |
| Private bytes | Exactly one owning parent per document, enforced by a CHECK across the owner FKs. Uploader is attribution only. Deny unscanned/quarantined bytes. Validate parent type/purpose pairs. File creation is staged and verified before a visible reference commits. Retry/clean up unreferenced objects. |
| Cross-cutting targets | Audit targets retain module, type and ID as historical evidence. Never cascade them. Job and notification references accept a closed type list and resolve via the parent module. A missing/inaccessible target suppresses delivery/download. |
| Effective policies | Serialize issue/policy activation on compatible locks. Prevent overlapping effective versions for the same setting. Store approved legal and monetary snapshots on issue. Freeze reporting account types and control mappings already used. |

## Query paths and operational notes

- Index `journal_entries(period,effective_date,id)`, `journal_lines(account,entry)`, `journal_lines(party,account,entry)`, project/category plus entry, settlement debit and credit IDs plus effective date, event (kind,party,due_date) and (posted_at,id). Reports constrain by business date before aggregation.
- Index lead (owner,stage), acquisition date/source, activity (lead,time,id), member (user,project), task (project,state,rank), task/milestone due dates and daily update (member,work_date). Use indexed normalized prefixes for name search.
- Index unique token digests, session (user,revoked_at), jobs (state,run_at,lease_until), notices (recipient,read_at), audit (target,time) and audit (actor,time). Never index/log a plaintext secret.
- Database constraints enforce row and natural-key rules. Transaction services enforce cross-row scope and workflow. The posting gateway is the sole ledger writer. Test with strict, FK- and CHECK-enforcing MySQL on the intended major/minor line, including duplicate-key and deadlock paths.
- Approve schema changes through Alembic, validate migrations against a prior-release clone and run ledger/attachment reconciliation after migration. Back up rows and file manifests to a common recovery point.

## Implemented local CRM schema (revisions 0003–0004)

Revision 0003 created `parties`, `contacts`, `leads`, `enquiries`, `meetings`, `followups`, `crm_events`, `crm_files`, `crm_commands` and the `crm_lock` serialization row from the frozen `migrations/crm_v3.py` snapshot. Revision 0004 is additive. It adds `leads.stage_changed_at` (backfilled, NOT NULL), `leads.won_at` and `leads.lost_at` (backfilled from the event history), `parties.website`, `parties.country` and `contacts.title`. It also adds the indexes `ix_leads_owner_stage`, `ix_leads_created`, `ix_followups_owner_done_due`, `ix_crm_events_at`, `ix_parties_email` and `ix_parties_phone`. Runtime code uses `migrations/crm_v4.py`, which copies the frozen v3 tables and appends the 0004 columns. Money uses DECIMAL(16,2). Downgrades are refused until an archival migration exists.

## Implemented local delivery schema (revision 0005)

Revision 0005 is additive and was applied after logical dumps of both schemas. It creates, from the frozen `migrations/projects_v5.py` snapshot:

| Table | Implemented fields and rules |
|---|---|
| `projects` | Name, client (`parties`), optional lead (`leads`), owner (`users`), status (Planning, Active, On hold, Completed, Cancelled), priority, start and due dates, planned budget DECIMAL(16,2), estimated hours, description, archived, version, timestamps. Reference `PR-000001` is derived from the id. |
| `project_members` | Project, user, role; unique (project, user). The owner is always a member. |
| `milestones` | Project, name, due date, done and completion time. |
| `tasks` | Project, optional parent task (one level), milestone and assignee, title, details, status (To do, In progress, Blocked, Review, Done), priority, due date, estimate, completion time, archived, version. Reference `TK-000001`. |
| `task_comments` | Task, author, body, time. Append-only for the runtime user. |
| `daily_updates` | User, day, completed, tomorrow, blockers, timestamps; unique (user, day). Company-level rather than per project. |
| `time_entries` | User, project, optional task, day, minutes with a CHECK of 1–1440, note. |
| `project_events` | Append-only project history: actor, kind, optional task, JSON detail, time. |
| `project_files` | Project, optional task, name, type, size, MEDIUMBLOB content, uploader. Append-only. |

It also adds `meetings.project_id` (nullable, indexed `ix_meetings_project_id`, foreign key `fk_meetings_project`) so internal meetings reuse CRM meeting records. Runtime code imports `migrations/runtime_v5.py`, which combines the v4 CRM tables with these. Runtime grants are least privilege: no DELETE except team membership and a founder's own time entries. Downgrades are refused until an archival migration exists. Milestones and tasks carry a `position` for ordering, and projects check non-negative budgets. This simplifies the planned delivery design above: daily updates are per founder rather than per project, and time entries record minutes rather than start and end times.

## Implemented local finance schema (revision 0006)

Revision 0006 is additive and was applied after logical dumps of both schemas. From the frozen `migrations/finance_v6.py` snapshot it creates `finance_lock`, `number_series`, `accounts`, `periods`, `counterparties`, `expense_categories`, `subscriptions`, `renewal_reminders`, `expense_requests`, `request_events`, `finance_events`, `posting_lines`, `journal_entries`, `journal_lines`, `settlements`, `prepaid_schedules`, `bank_statements`, `bank_lines`, `recon_matches`, `recon_members` and `finance_files`, and seeds the 21-account chart and 12 expense categories.

- `journal_lines` stores DECIMAL(15,2) debit and credit with CHECK constraints allowing exactly one positive side.
- `finance_events.dedupe_key` is unique (business reference per account or counterparty, with a generation suffix freed by reversal), `reverses` is a unique self-reference, and `source_type`/`source_id` is unique for Phase 5 documents.
- `post_entry(batch, event)` (SQL SECURITY DEFINER) is the only writer of `journal_entries` and `journal_lines`. It validates the open period, balance, active postable accounts and required counterparties, then removes the staged `posting_lines`. `close_period` closes only the earliest open month.
- Triggers reject UPDATE and DELETE on `finance_events`, `journal_entries`, `journal_lines`, `settlements` and `bank_lines`, reopening or deleting a closed period, and changes to a finalized statement.
- `renewal_reminders` is unique on (subscription, renewal date, offset), so each 30/15/7/1-day notice is recorded once.
- The runtime user has SELECT only on the journal tables and EXECUTE on the two procedures. `demo_metrics` is retained but no longer read.


## Phase 5 addendum: migration 0007

Adds `company_profile`, `documents`, `document_lines`, `payments`, `payment_allocations` and `document_events`. Issued documents and their lines are frozen by triggers; payments, allocations and events are append-only; the runtime user cannot delete documents. Each issued document stores its snapshot JSON, SHA-256 and the posting event id (unique).

## Final refinements addendum: migration 0008

Adds `users.title` (display designation, default empty) and `users.password_initial` (boolean, default false) plus the `change_password(target, current_hash, replacement_hash, keep_session)` DEFINER procedure. Additive and reversible; no records are deleted. Retired accounts keep their rows, assignments and audit history with `active = 0` and no sessions. A dump is taken first with `scripts/backup.py`.

## Migration 0012

The finance routines lock the singleton and read current session, user and seat rows with locking reads. Sensitive actions also check the last verification time. The database checks issuer identity, canonical snapshot digest and journal or payment ownership when creating official documents. Line edits lock their parent. The close procedure checks bank coverage under READ COMMITTED.

Runtime may append attributed opening reviews and read historical advance exceptions. Migration 0012 compares each existing advance debit with its funding as of posting and the author of its posted journal. It records exceptions without rewriting journals or settlements. Both startup and posting consult those exceptions.
