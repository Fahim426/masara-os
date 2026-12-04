# Accounting design

**Books of record.** Keep one AED accrual ledger. Only the designated finance founder may authorize official financial changes. An invoice, its journal and its source links commit together. A payment settles a receivable or payable. Cash collection and revenue recognition are separate events.

## Chart and recognition

| Example codes | Classification and use |
|---|---|
| 1000 Cash, 1010 Operating bank | Asset, debit normal. Separate control per real till or bank account and reconcile each bank separately. |
| 1100 Trade receivables, 1150 Recoverable input VAT, 1500 Equipment | Assets. AR requires a customer on every line. Input tax requires approved recovery treatment. |
| 2000 Trade payables, 2100 Output VAT, 2200 Customer advances | Liabilities, credit normal. AP requires a supplier/payee. Deferred revenue requires customer, source advance and project when applicable. |
| 3000 Capital, 3100 Retained earnings | Equity, credit normal. Support opening equity and standard statements. |
| 4000 Services revenue, 4100 Other income | Income, credit normal. Recognize earned services under the approved policy. |
| 5000 Direct project costs, 6100 Hosting, 6200 Professional fees, 6900 Miscellaneous | Expenses, debit normal. Capture project and category at posting. Miscellaneous requires a description and receipt or documented exception. |

Finance configures accounts, control mappings, categories, policy versions and fiscal calendar. Block posting to inactive accounts, parent rollups or unsupported currencies. Protect control accounts from arbitrary manual journals. Opening and correction templates must supply the same party, source, dates and dimensions as ordinary control-account postings. Require finance sign-off on opening balances and an aged item list per party.

## Pricing, VAT and document evidence

Use Python Decimal and MySQL DECIMAL throughout. JSON uses decimal strings. Reject floats, negative commercial quantities and mixed currencies in V1. Proposed calculation for tax-exclusive services uses extended quantity × rate at full precision, applies the line discount (fixed amount or percentage), rounds net to fils, rounds tax on that net to fils and sums stored line values. Proposed rounding is half-up, subject to adviser sign-off. Limit discounts to the line basis. Under a **hypothetical 5% test policy**, four units at AED 2,500.00 less a 10% discount yield AED 9,000.00 net, AED 450.00 tax and AED 9,450.00 gross.

Separate “registration unconfirmed”, “unregistered”, “standard”, “zero-rated”, “exempt” and “out of scope”. A blank rate is an incomplete decision. Freeze effective policy, taxable basis, amount/rate, recovery fraction, tax point, address, registration identifiers, legal wording, template version and terms on the document. Unregistered policy suppresses VAT collection and uses an approved document label. Block unsupported tax-inclusive, reverse-charge, cross-border or other required treatments pending a signed example and implementation. Confirm applicability and structured eInvoicing obligations before production issuance. [FTA VAT](https://tax.gov.ae/en/taxes/Vat.aspx) · [UAE Ministry of Finance eInvoicing](https://mof.gov.ae/en/about-us/initiatives/einvoicing/)

A quote schedule partitions each agreed line's net **and** tax across stages. Assign any rounding remainder to the last stage. Validate stage totals against the accepted revision. Issuing an invoice consumes a unique stage. An invoice with separately agreed extra scope needs its own supporting reference.

## Posting catalogue

Amounts below are AED. The 5% figures illustrate an approved synthetic test configuration. Each row is one separately balanced event unless marked otherwise.

| Event | Debit | Credit | Evidence and rule |
|---|---|---|---|
| Draft, quote issue/acceptance, expense request/approval | — | — | No ledger posting. Approval can authorize a subsequent bill or reimbursement payable. |
| Earned service milestone invoice | AR 10,500 | Services revenue 10,000 + Output VAT 500 | Freeze issued document, due date and project. Create one AR debit open item. |
| Customer pays part of the invoice | Bank 4,000 | AR 4,000 | Settle AED 4,000 on that customer's items. Produce receipt from posted event. AED 6,500 remains. |
| Credit for AED 1,000 of net services | Services revenue 1,000 + Output VAT 50 | AR 1,050 | Reference original line, reason and remaining creditable quantity/tax. Allocate against its residual. AED 5,450 remains. |
| Customer pays final balance | Bank 5,450 | AR 5,450 | Settle remaining AED 5,450. Original invoice, both receipts and credit note stay visible. |
| Advance invoice, net 3,000, tax due at invoice under sample policy | AR 3,150 | Customer advances 3,000 + Output VAT 150 | Record contract liability until earned. Tax point must match the approved policy. |
| Collection of advance invoice | Bank 3,150 | AR 3,150 | Settle AR. The AED 3,000 liability continues. |
| Final earned stage on AED 10,000 net contract | AR 7,350 | Services revenue 7,000 + Output VAT 350 | Final installment bills only the remaining contract price. |
| Recognize earned advance on completion | Customer advances 3,000 | Services revenue 3,000 | Reference first advance and acceptance evidence. Lock source and cap cumulative releases at uncredited, unrecognized net. No second VAT charge. |
| Supplier bill for project service | Direct project costs 1,000 + Recoverable input VAT 50 | AP 1,050 | Approved eligible input tax in this fixture. Without recovery, expense/capitalize the unrecoverable amount. |
| Part pay supplier | AP 600 | Bank 600 | Settle AP debit/credit items, AED 450 payable remains. |
| Cash expense paid immediately | Hosting 200 | Cash 200 | For a paid receipt, post directly once. An outstanding supplier bill must use AP settlement. |
| Employee reimbursement | Expense 300, then AP 300 on payout | AP 300, then Bank 300 on payout | Two distinct events. Use the claimant's payee identity and request as the originating source. |
| Refund customer credit after a paid invoice was credited | AR 1,050 | Bank 1,050 | Match refund debit to the unapplied AR credit for the same party. |
| Bank transfer | Operating bank B 2,000 | Operating bank A 2,000 | Both cash legs are internal for cash-flow reporting. |
| Fixed asset purchase paid in cash | Equipment 5,000 | Bank 5,000 | Investing cash outflow. Opening capital contribution if required uses Dr Bank / Cr Capital as financing under approved policy. |
| Manual adjustment | Approved debit distribution | Equal approved credit distribution | Require support, reason and project/party/cash-flow dimensions where applicable. Block generic direct posting to AR/AP/VAT/advances. |

For a credit against an advance, debit the residual advance liability first and reverse the applicable output tax under the approved policy. Require a linked earned-revenue adjustment for any portion already recognized. Block credits above original line net/tax less prior credits. Formal invoice correction after issue uses a credit note and, if required, a separately numbered linked corrective invoice with its own approved business reference. Preserve the original stage consumption.

## Posting transaction and concurrency

1. Require live seat, CSRF, a unique idempotency key and a source business identity. Canonicalize inputs and hash them. Within one transaction reserve `(actor,operation,key)`. A committed repeat returns the stored result after current authorization. Different payload with the same key returns 409. A transient error rolls back the reservation.
2. All commands lock the finance seat first, followed by affected periods in date order, source headers in stable table and ID order, open-item lines by ID and finally number series. Include bank or reconciliation parents among the source headers when touched. Take current locking reads and recheck actor, date, version, residuals, stage or credit limits and source status. A bounded retry of the entire transaction handles deadlock/lock timeout using the original key. Recheck everything on retry. [MySQL locking reads](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html)
3. Calculate lines from the server's validated source. A narrow database posting routine with EXECUTE permission is the only runtime path to insert journals/lines and seal official sources. It validates the open period, typed dimensions, counts, positive single-sided lines and exact aggregate equality. Restrict direct writes to finalized tables, including from the normal API and worker. A routine participates in the caller's transaction and must never issue its own COMMIT. Separate migration privileges are offline.
4. Insert event and one unique journal entry for the event, all lines, settlement rows, gap-controlled number where applicable, immutable snapshots, audit record, document job and stored result. Commit once. On validation failure no official number, orphan journal, settlement or notification survives.
5. Use database business uniqueness even if two clients use **different** request keys. Examples include accepted stage for a contract invoice, unique client + authorized billing instruction/contract installment reference for a manual or corrective invoice, supplier + their invoice reference for AP, bank/cash account + durable transaction/reference for payment, request for reimbursement and source event for journal. For manual receipts require a unique evidence voucher or till receipt reference. A plausible duplicate without a reliable discriminator goes to finance for review before posting. Never deduplicate solely by amount/date.
6. Render receipt/PDF only from committed data. On failure mark artifact pending/failed, retry same logical artifact. Never re-post. For malicious infrastructure operators, off-server audit and backup custody provide detection/recovery beyond application immutability.

## Open items, corrections and closing

- A debit item residual is original debit minus net effective allocations. A credit item residual is original credit minus the same net allocations. Settlements link positive opposing items on the same party and control account. A receipt may pay multiple invoices and an invoice may receive multiple payments. Reject accidental over-allocation. Carry a deliberately approved customer credit on account with its own source and show it separately.
- A settlement date cannot precede either item. For a backdated allocation or compensation, lock both lines, reconstruct their dated residuals at every later affected allocation date through today and reject any negative or excess historical residual. Disallow future effective postings by default. AR opening + posted movements = closing AR = outstanding debit items less unapplied credit items. AP uses the opposite sign. A settled invoice has zero residual even if its customer has unrelated credit.
- Reverse a payment with a new dated opposite journal, full compensating settlement rows effective in an open period and matching the old receipt to its offset. The invoice reopens as of the reversal date. Corrections after a closed month take effect in the next applicable open period. Keep issuing dates, reasons, original numbers and symmetric trace links. Require a correction to any finalized bank match through an open reconciliation adjustment. Never erase a bank line.
- Bank reconciliation imports a statement plus immutable line IDs. Group statement lines and posted cash lines for one bank account, compare signed totals exactly, check period cutoff and uniqueness of active membership. Finalization verifies statement opening + lines = closing and explains ledger-vs-statement differences as dated outstanding items. Fees or interest require a separate approved entry. Reconciliation changes matching information only.
- Close the earliest open month in sequence. Lock the period against posting, allocation and reconciliation changes. Verify trial balance, AR/AP tie-outs, bank reconciliation and outstanding items, tax and advance schedules, open approvals/drafts disposition and snapshot of reports. Commit status, closing actor/time and audit together. Failed checks leave it open. V1 has no reopen command.
- For annual reporting, compute cumulative prior-year profit in retained earnings and current-year profit separately in equity. Do not additionally journal a year-end profit transfer under this presentation convention. Include pre-cutover retained earnings once in the opening entry. Verify assets = liabilities + equity through every year boundary.

## Financial report arithmetic

| Report | Rule and control |
|---|---|
| GL and trial balance | GL lists effective-date entries with running balance by account. Trial balance shows opening, period debit/credit movement and closing sides, including accounts with opening balances and no movement. Total debits equal total credits. |
| P&L and profitability | Income less expenses, including direct costs. Use posted project dimensions for profitability. Reconcile project totals plus unassigned to company totals for the same accounts. |
| Balance sheet | Cumulative assets, liabilities and equity as of date. Distinguish unapplied credits and material customer/supplier credit balances per approved presentation. Report current earnings only once. |
| Cash flow | Direct method. Assign operating/investing/financing class to each external cash line, split mixed payments explicitly, exclude internal transfers and opening entries from period flows. Opening cash + net external flows = closing cash. Treat cutover balances as opening at the reporting boundary. |
| Aging and taxes | Age original positive residuals by due date at cutoff (current, 1–30, 31–60, 61–90, 91+ days). Expose unapplied cash/credits separately. VAT summaries use frozen tax treatments and tax points with a bridge to GL where dates differ. |

Finance approval must establish cutover, opening items, applicable tax points, recognition evidence, partial input recovery, rounding and reporting classifications before using live books.

## Implemented in Phase 4

The local implementation, its posting catalogue, controls and worked AED reconciliations are recorded in the [Phase 4 report](archive/reports/PHASE_4_COMPLETION.md). Differences from the full design above: VAT accounts are seeded but inactive until a VAT policy is approved; quotations, invoices, credit notes and customer payments are Phase 5 and will post through the same gateway; year-end earnings are computed in reports rather than journaled; the fiscal year is assumed to be January–December pending finance sign-off.


## Phase 5 and 6 addendum: billing postings and reports

Billing documents post through the Phase 4 gateway with `source=("invoice", document_id)`. Advance invoices credit 2200 Customer advances; milestone and final invoices credit 4000 only for `total − prior billed`; payments debit cash and settle receivable lines, with any excess credited to 2200; credit notes debit 4000 (or 2200 for advance invoices) and credit 1100. Quotations never post. Invoice state is derived from the ledger residual. Reports keep invoiced, recognized and cash figures separate. See [Phase 5](archive/reports/PHASE_5_COMPLETION.md) and [Phase 6](archive/reports/PHASE_6_COMPLETION.md).

## Release corrections

A quotation’s contractual usage is posted project income from its invoice family plus the residual on its own invoiced advances. Credits, reversals and compensations take effect on their journal or allocation dates. Issue checks every subsequent day on which usage changes. Unrelated deposits settle amounts owed without changing contractual scope. A claimant payment is limited by the lowest net payable from its effective date forward, including unallocated payments.

Statement coverage starts at the earlier of the first bank posting and first statement. An open statement overlapping a close prevents it. Report date defaults use the Dubai business day. Archiving a project retains its financial activity in period reports.

Before ordinary production posting, the finance founder attests the reconciled opening ledger or an explicitly reconciled zero opening, the applicable no-VAT-charged treatment and an evidence reference. The review records the profile revision and last opening change. Another opening, its reversal or a profile revision requires fresh approval. A different tax treatment requires accountant direction and software support before use.
