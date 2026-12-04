# Roles, capabilities and record scope

An employee may capture an enquiry for themselves and access their own unlinked intake. Once linked, lead ownership controls access. For reimbursements the claimant can choose their verified payee profile or an authorized expense payee. This selector exposes only the minimum identity fields.

An active user has one membership (founder or employee) and may also hold an independent administration flag. The finance seat points to exactly one active founder. Evaluate membership, capability, record scope and resource state on the server for every request and job. Founders retain financial read access regardless of administration duties.

## Permission matrix

**All** means company-wide. **Scoped** means only the actor's assigned lead, current project membership or own record as specified. **Seat** requires the active finance designation. **—** denies the capability. The last column lists permissions added by the admin flag to the user's existing membership. It is never a standalone financial role.

| Operation | Employee | Founder | Finance founder | Admin flag adds |
|---|---|---|---|---|
| Change own password, inspect/end own sessions | Own | Own | Own | — |
| Provision employee, disable ordinary account, revoke ordinary sessions | — | — | — | Yes |
| Assign employee project work / lead ownership | — | All | All | — |
| Promote to founder/admin, transfer finance seat, change protected recovery identity | — | — | — | — |
| Read CRM / create enquiry, update lead, notes, follow-ups | Scoped | All | All | — |
| Convert assigned lead or mark lost with reason | Scoped | All | All | — |
| Read or update client/contact directory | Scoped operational detail | All | All | — |
| Draft/revise quotation content | — | All drafts | All drafts | — |
| Issue quotation, record customer acceptance/rejection, supersede official offer | — | — | Seat | — |
| Create project from accepted quote, manage team, milestones and deadlines | — | All | All | — |
| Tasks, Kanban, comments, project attachments | Scoped | All | All | — |
| Write daily updates / time entries | Own, scoped project | Own | Own | — |
| Read work logs and work reports | Own + assigned project team updates | All | All | — |
| Submit/edit unsubmitted expense, see progress | Own | Own | Own | — |
| Approve/reject expenses, configure categories or recurring rules | — | — | Seat | — |
| View finance dashboard, official quotes, billing, journals, financial reports and exports | — | All | All | — |
| Create/edit invoice, credit, payment, bill, journal or refund draft | — | — | Seat | — |
| Issue/post, reconcile, allocate, reverse, close period or change finance policy/chart | — | — | Seat | — |
| Create/upload/download contract or financial evidence | Project files only, own claim evidence | Read all, upload contracts/claim evidence/draft quote files | All within state rules | — |
| Internal reminders, search and command palette | Scoped | Scoped to readable records | Scoped to readable records | Admin destinations |
| Inspect business timeline / audit | Scoped business timeline | Business history incl. finance | Business history incl. finance | Sanitized security/admin audit |
| Re-run an authorized export or download own export | Within current scope | Within current scope | Within current scope | — |
| Alter posted records, delete audit rows, reopen a closed period in V1 | — | — | — | — |

A founder who also administers the system still needs the seat to issue an invoice. An employee administrator may see security events but receives no financial totals, global business search counts or financial attachment previews. Attach financial evidence to its financial parent. Finance PDFs inherit the source document's access restrictions.

## Enforcement and delegation

- Resolve current identity/role server-side. Lists and aggregations apply SQL predicates before pagination/counts. Fetch individual objects using the same predicate. Missing or out-of-scope objects return a common 404. A known forbidden capability returns 403. State conflicts use 409.
- For financial writes, check membership, active user and current seat under lock in the same transaction as posting. Check document state and period independently of role. Authorization on the draft never implies authorization on a later issue or posting call.
- Verify nested objects independently and together. Assignment to Project A grants access to A's authorized operational files and tasks. Verify milestone, task, project and author relationships even when IDs come from a permitted parent URL.
- Changes to identifiers, bank details or tax identity on master records cannot rewrite issued snapshots. Official bank/payment instructions and seller identity belong to finance-approved policy. Finance reviews customer data before issue.
- Only the employee membership can be provisioned by normal user administration. No impersonation, administrative reset-to-known-password, broad role editor or email redirect for protected founders. Ordinary admin revocation can terminate employee sessions for safety. Protected access recovery requires verified custodians.
- Bootstrap and succession are out-of-band operations. Verify two named custodians through independent channels, check the replacement is an active founder, atomically swap the singleton seat, increment auth epochs and revoke affected sessions, then append an audit event and notify all founders. Ordinary API/admin credentials cannot call this operation. Apply equivalent custody to founder recovery identity, founder roster and admin promotion. Keep one seat throughout transfer.
- The job runner can render an already authorized source or deliver a due notification. Recheck current access at generation/delivery and download. Jobs receive no posting credential.

## Required negative checks

Exercise each matrix row using an employee, employee admin, ordinary founder, founder admin and finance holder. Repeat with an expired session, changed membership, wrong object parent, guessed ID and stale browser tab. A seat transfer racing a posting must have a single observable order. A former holder cannot post after transfer commits. Validate response bodies, totals, search snippets, export files and notifications as well as HTTP status.


## Phase 5 and 6 addendum

| Action | Finance founder | Other founders | Teammates |
|---|---|---|---|
| Draft or edit own quotation | Yes | Yes | No |
| Issue, accept, decline quotation; issue a prepared revision (any founder may prepare the revision draft, L01) | Yes | No | No |
| Create or issue invoice, void | Yes | No | No |
| Record or reverse payment, credit note, refund | Yes | No | No |
| Edit company profile | Yes | No | No |
| Read documents, reports, timelines, search | Yes | Yes | No |
Enforced on the server; the UI hides what the server would refuse.

## Final refinements addendum

Exactly four accounts are active: Shahin (finance seat), Fahim, Abner and Hafiz (Co-founder & CEO). None has the technical administrator flag. Designations are display titles only and confer no authority. Every active founder may change their own password (`POST /me/password`, current password and CSRF required); doing so signs out their other sessions. The Documents index is readable by founders and lists billing and finance sources only for accounts with finance read access; another founder's draft expense request files stay hidden.

Opening reconciliation approval belongs to the designated finance founder and requires recent authentication. Each founder can read the approval state. During explicit production onboarding, the server exposes only activation, authentication, MFA and the finance setup routes listed in the release runbook. Normal business requests receive 503.
