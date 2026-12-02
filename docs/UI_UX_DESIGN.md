# Interface and document design

**Current direction (Phase 2, December 2026).** The MASARA OS Business Overview reference replaces the earlier floating-rail direction. The application uses a full-height Forest Night sidebar (260 px expanded, 76 px compact, drawer below 1024 px) with the ivory compact logo, labelled module icons, an expandable CRM group, an active indicator with a brass edge, and the signed-in founder with an account menu at the foot. A 64 px top bar carries breadcrumbs, `Ctrl/Cmd K` search, theme, notifications and a contextual Create menu. The dashboard is a full-width main column plus a 300–360 px contextual right column when the work area is at least 1120 px wide. Below that width, the right column moves under the main content. Main rows: four KPI cards; financial performance (labelled demo) beside the live sales pipeline; my active leads beside leads by source; demo projects beside personal follow-ups. Right column: quick actions, pending approvals, upcoming follow-ups and renewals, recent activity. Every card carries a Live, Demo data or Planned badge. Procurement, inventory and HR shown in the reference are excluded from V1. The sections below record the original planning detail where it still applies.

The supplied dashboard places a personalized welcome above a narrow floating rail, four compact metrics, a wide trend chart and smaller action cards. MASARA OS uses that hierarchy for a founder's morning review. A founder can see what changed in the books, which invoice needs collection and which project needs attention without navigating away from home.

## Brand sources inspected

All paths in this table are relative to the [nested brand kit](../masara-ai-brand-kit-reference/masara-ai-brand-kit-reference/). The kit supplies JPG and PNG artwork. No font binaries, editable document layouts or vector originals were found.

| Material | Design instruction |
|---|---|
| [Guidelines](../masara-ai-brand-kit-reference/masara-ai-brand-kit-reference/01-Guidelines/PNG/) | Pages 00–07 cover the woven eight-point mark, logo suite, protected space, misuse, palette, type and imagery. Use original lockups at their native proportions. |
| [Logo exports](../masara-ai-brand-kit-reference/masara-ai-brand-kit-reference/02-Logos/PNG-transparent/) | Primary forest on light for login and document headers, primary ivory on dark. Compact one-line for narrow expanded headers, mark for the rail, supplied favicon below minimum mark size. Bilingual lockups for approved Arabic-first output. |
| [Brand pictures](../masara-ai-brand-kit-reference/masara-ai-brand-kit-reference/03-Brand-pictures/PNG/) | Forest/ivory paper, lattice, signage, banners, palette/type and stationery establish placement. The stationery mockup (`masara-06-stationery.png`) guides letterhead and the restrained brass rule. |
| [Backgrounds](../masara-ai-brand-kit-reference/masara-ai-brand-kit-reference/04-Backgrounds/PNG/) | One original forest sweep or grain may fill the secondary login panel. Keep operational tables, PDF line items and charts on plain surfaces. |
| [Business cards](../masara-ai-brand-kit-reference/masara-ai-brand-kit-reference/05-Business-card/PNG/) | Forest mark side and ivory contact side demonstrate margins, accent and tone. Contact details printed on examples are placeholders. Use verified seller data on official documents. |

Preserve clear space of one X around each lockup, where X is the width of the star's open centre. Primary logo minimum is 120 px on screen or 30 mm in print. Mark minimum is 24 px or 6 mm. Below 24 px use the supplied favicon. Place the logo top left on documents and screens, on an uncluttered field. Never redraw the weave, typeset a substitute wordmark, recolor, distort, rotate or add effects.

## Tokens

The eight raw colors below are transcribed from the [colour guideline](../masara-ai-brand-kit-reference/masara-ai-brand-kit-reference/01-Guidelines/PNG/05-colour.png). The interface aliases, layout dimensions and timing are proposed product values.

| Brand token | Hex | Light mode | Dark mode |
|---|---|---|---|
| Masara Forest | `#0F2E23` | Headings, body, primary button, active rail | Raised card |
| Masara Ivory | `#F6F2EA` | Canvas and paper | Primary text, reversed mark, selected control |
| Masara Brass | `#A8773B` | One thin accent or chart detail | Accent on quiet surfaces |
| Forest Night | `#0B211A` | High-emphasis ink where needed | Canvas |
| Forest 700 | `#1D5640` | Hover, link and revenue series | Secondary field, selected surface |
| Sand | `#E6DECE` | Sunken filters and quiet separators | Light foreground detail |
| Sage | `#A9BDB1` | Quiet chart fill and decorative dividers | Secondary text and icons |
| Brass Text | `#7A5420` | Warning text and secondary chart series | Use Ivory/Sage for readable labels |

Light cards can use plain white as a neutral paper surface. Use Forest-on-Ivory (13.10:1), Brass Text-on-Ivory (6.03:1), Sage-on-Forest (7.39:1) and Sage-on-Forest Night (8.50:1). Brass-on-Ivory measures 3.50:1 and is reserved for accents/large graphics. Pair status text with shape. Use an outlined alert triangle with “Overdue 8 days”, a check with “Posted” and a lock with “Closed”. A destructive action has explicit wording and a confirmation with its financial consequence. Focus rings use Forest on light, Ivory on dark, with a contrasting offset when needed.

| Type or layout role | Specification |
|---|---|
| English | Masara Sans, the kit's Readex Pro variant with a plain capital I. Headings 500, body 300, 400 for dense controls and numeric tables, emphasis 600. Local prototypes fall back to licensed Readex Pro when available, then to system sans-serif. A fallback is recorded as such. |
| Arabic/formal | Tajawal 400/500/700, RTL and one size larger than English. Cormorant Garamond for formal lines or a short quotation only. Confirm embeddable originals and glyph coverage before final PDF approval. |
| Scale | Page title 28–32 px, KPI 26–32, section 18–20, body 16, table 14–16, metadata 13–14. Use tabular numerals where available, consistent decimals, aligned totals and explicit AED label. |
| Spacing/surfaces | 4 px base, 8/12/16/24/32 spacing, 16 px card radius, 12 px inputs, pill for search/rail. Card padding 20–24 desktop, 16 mobile. Use one soft elevation on the floating rail or an open popover. |
| Motion | 120–180 ms focus/hover/expand transitions. Respect reduced motion. Preserve keyboard focus and avoid chart replay after routine refresh. |

## Dashboard composition

Desktop uses a 64 px collapsible rail, 24 px gutter and a 12-column content grid with 16 px gaps. The header has the supplied mark, “Hello, {first name}”, the reporting period, global search (`Ctrl/Cmd K`), notifications and the account menu. Keep searches and filters visible on return from a drill-through.

| Row | Span on 12-column desktop | Content and action |
|---|---|---|
| 1 | 3 + 3 + 3 + 3 | Monthly revenue, monthly expenses, net profit, cash as of date. A Forest cash card anchors the row. Selecting a card opens its matching ledger/report filter. |
| 2 | 6 + 3 + 3 | Revenue vs expenses line chart with time-range control and data-table toggle. Next card shows open invoice value, overdue amount and aging link. Third shows personal task progress with completed/assigned counts and open blockers. |
| 3 | 6 + 3 + 3 | Sales pipeline by stage, open leads/value and cohort conversion. Active projects and upcoming milestones. Pending follow-ups with owner, due date and a route to the lead. |
| 4 | 6 + 6 | Recent posted transactions and team activity. Show a short chronological list and “View all”. Role checks apply before computing counts. |

This converts the reference's balance chart, gauge/profile, wallet and transfer tiles into operational questions. Reserve a gauge for a defined numerator/denominator. No fake sparklines, social counters or fabricated revenue. A first-use dashboard shows real zero balances plus prompts the viewer may act on. Employees get assigned tasks, project deadlines, lead follow-ups and daily work. The grid closes around cards they can access.

Tablet (768–1199 px) uses two cards per row, a full-width chart and a rail/drawer according to space. Below 768 px use a single column, two small KPI cards only if the labels and AED values fit, navigation drawer and compact search trigger. At 320 px and 200% zoom all actions remain reachable. Wide ledgers scroll inside a labeled region with visible row identity and a compact detail view.

## Routes and navigation

Rail groups are Home, CRM, Quotations, Projects, Accounts, Reports and Documents. Anchor settings/account at the foot. Expand into labeled navigation on request. Tooltip and accessible name are required for collapsed icons. Show a destination only when authorized. Every child view has breadcrumbs, a meaningful page title and a stable deep link.

| Screen | Route under `/admin` | Views and principal actions |
|---|---|---|
| Authentication | `/login`, `/activate`, `/reset` | Plain forest logo, email/password, reset flow, concise inline errors. Optional forest artwork on wide layouts. Account creation is by invitation. |
| Home | `/dashboard` | Period selector, cohort/as-of labels, bento and source drill-through. |
| CRM | `/crm`, `/crm/leads/:id`, `/crm/clients/:id` | Pipeline/list, enquiries, clients and contacts, follow-up agenda. Lead detail includes owner, notes, next action, conversion and loss reason. |
| Quotes | `/quotations`, `/quotations/:id` | Filtered list, version comparison, line editor, schedule, scope, terms, preview and decision history. Accepted revision exposes project/invoice actions to the permitted actor. |
| Projects | `/projects`, `/projects/:id` | Overview, members, board/list, milestones, documents, daily updates, optional time and weekly report. |
| Accounts | `/accounts`, `/accounts/invoices/:id`, `/accounts/transactions/:id` | AR and AP lists, stage invoices, payments, credit notes, requests, categories/recurrences, chart, journals, bank reconciliation and period close. Detail shows source, effective date, audit, allocations, PDFs and available correction. |
| My expenses | `/expenses` | Own requests, receipt upload, review state and returned-request edits. |
| Reports | `/reports`, `/reports/:kind` | Financial, sales and delivery reports. Date/as-of/owner/project filters, line drill-down, close state, printable preview, PDF and XLSX. |
| Files and inbox | `/documents`, `/notifications` | Scoped files by parent, scan/render states, due reminders and private downloads. |
| Personal and admin | `/settings/profile`, `/settings/sessions`, `/settings/users`, `/settings/audit` | Theme, session termination, employee administration and filtered audit. Finance settings are under `/accounts/settings`. |

## Interaction and output acceptance

- Every list has helpful loading, empty, filtered-empty, failed/retry and loaded states. Preserve edits on validation failure, summarize fields and focus the first error. Announce success via live region, link to the resulting record and disable accidental resubmission while pending.
- The command palette supports navigation, search and scoped actions. Arrows move, Enter selects, Escape restores focus. Return only authorized results. Chart tooltips have keyboard equivalents and a table of values. Board actions include keyboard “Move to…”. Prefer persistent labels, visible focus, 44 px touch targets and meaningful text for status. Review WCAG 2.2 AA. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)
- Finance screens show an action-specific review with debit/credit or balance impact, effective date, attachments and reason. “Issue invoice”, “Post payment”, “Reverse payment” and “Close November” must be distinguishable. Read-only viewers see official status and history.
- A4 quotes, invoices, credits and receipts use a primary logo at top left, restrained brass rule, verified seller/customer blocks, number/revision/date, repeating line headers, right-aligned amounts, net/tax/gross, terms, page numbers and support/reference details. Quotes add scope/validity and billing schedule. Invoices add due date. Credits name original and reason. Receipts list allocations and remainder. Report headers carry filters, cutoff and provisional/closed status. Wrap long descriptions, keep totals together and test multipage bilingual samples. Proof the actual output in grayscale and color.
- Use the same table, filter, detail and status components for all modules. Review both themes at 320, 768 and 1440 px with keyboard, screen reader, long names, large AED values and real empty/error states before visual sign-off.
