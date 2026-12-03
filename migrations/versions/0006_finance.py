"""Phase 4: accounting kernel, expenses, banking, subscriptions and renewals.

Additive. Creates finance tables, seeds the AED chart of accounts and expense
categories (configuration only, no transactions), and installs:

* ``post_entry``: the only routine that writes journal entries and lines. It
  validates the open period, balanced positive single-sided lines, active
  posting accounts and counterparties on control accounts. It never commits;
  it joins the caller's transaction.
* ``close_period``: closes the earliest open month.
* Triggers that refuse UPDATE/DELETE on posted events, journals, settlements,
  bank statement lines and closed periods.

Downgrade succeeds only while no financial event has been recorded.
"""

from datetime import datetime
from alembic import op
import sqlalchemy as sa
from migrations.finance_v6 import meta, tables, accounts, categories, finance_lock, number_series

revision = "0006"
down_revision = "0005"

CHART = [
    # code, name, kind, control, term, cash_flow, active, system, description
    ("1000", "Cash on hand", "asset", "cash", "current", "operating", True, True, "Petty cash and till."),
    ("1010", "Operating bank", "asset", "bank", "current", "operating", True, True, "Main AED business account."),
    ("1100", "Trade receivables", "asset", "receivable", "current", "operating", True, True, "Amounts customers owe. Every line names the customer."),
    ("1150", "Recoverable input VAT", "asset", "tax", "current", "operating", False, True, "Inactive until a VAT policy is approved."),
    ("1200", "Prepaid expenses", "asset", "prepaid", "current", "operating", True, True, "Costs paid in advance and recognized monthly."),
    ("1500", "Equipment", "asset", "none", "non_current", "investing", True, False, "Computers and office equipment."),
    ("2000", "Trade payables", "liability", "payable", "current", "operating", True, True, "Amounts owed to suppliers and founders awaiting reimbursement."),
    ("2100", "Output VAT", "liability", "tax", "current", "operating", False, True, "Inactive until a VAT policy is approved."),
    ("2200", "Customer advances", "liability", "advance", "current", "operating", True, True, "Cash received before the service is earned."),
    ("3000", "Capital", "equity", "none", "current", "financing", True, True, "Opening and contributed capital."),
    ("3100", "Retained earnings", "equity", "none", "current", "financing", True, True, "Opening retained earnings. Prior-year profit is computed, not journaled."),
    ("4000", "Services revenue", "income", "none", "current", "operating", True, True, "Earned service revenue."),
    ("4100", "Other income", "income", "none", "current", "operating", True, False, "Interest and other income."),
    ("5000", "Direct project costs", "expense", "none", "current", "operating", True, False, "Subcontractors and costs for client delivery."),
    ("6100", "Hosting and software", "expense", "none", "current", "operating", True, False, "Software subscriptions, hosting and domains."),
    ("6200", "Professional fees", "expense", "none", "current", "operating", True, False, "Legal, accounting and advisory fees."),
    ("6300", "Marketing", "expense", "none", "current", "operating", True, False, "Advertising and promotion."),
    ("6400", "Office and administration", "expense", "none", "current", "operating", True, False, "Rent, licences, supplies and government fees."),
    ("6500", "Travel", "expense", "none", "current", "operating", True, False, "Transport and accommodation."),
    ("6600", "Bank charges", "expense", "none", "current", "operating", True, False, "Bank and payment fees."),
    ("6900", "Miscellaneous expenses", "expense", "none", "current", "operating", True, False, "Requires a description and a receipt or documented exception."),
]

CATEGORIES = [
    # code, name, account code, misc
    ("SUBS", "Software subscriptions", "6100", False),
    ("HOST", "Hosting and domains", "6100", False),
    ("PROF", "Professional fees", "6200", False),
    ("MKT", "Marketing", "6300", False),
    ("OFFICE", "Office and administration", "6400", False),
    ("TRAVEL", "Travel", "6500", False),
    ("BANK", "Bank charges", "6600", False),
    ("SUBCON", "Subcontractors (project delivery)", "5000", False),
    ("MISC", "Miscellaneous", "6900", True),
    ("MISC-COUR", "Courier and postage", "6900", True),
    ("MISC-MEAL", "Meals and refreshments", "6900", True),
    ("MISC-PRINT", "Printing and stationery", "6900", True),
]

IMMUTABLE = {
    "finance_events": "Posted financial events are immutable",
    "journal_entries": "Posted journals are immutable",
    "journal_lines": "Posted journal lines are immutable",
    "settlements": "Settlements are immutable. Record a compensating settlement",
    "bank_lines": "Imported bank statement lines are immutable",
}

POST_ENTRY = """CREATE PROCEDURE post_entry(IN p_batch CHAR(36), IN p_event INT)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_date DATE DEFAULT NULL;
  DECLARE v_actor INT;
  DECLARE v_period INT DEFAULT NULL;
  DECLARE v_status VARCHAR(8);
  DECLARE v_n INT;
  DECLARE v_valid INT;
  DECLARE v_dr DECIMAL(18,2);
  DECLARE v_cr DECIMAL(18,2);
  DECLARE v_entry INT;
  SELECT effective_date, prepared_by INTO v_date, v_actor FROM finance_events WHERE id = p_event;
  IF v_date IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unknown financial event';
  END IF;
  IF EXISTS (SELECT 1 FROM journal_entries WHERE event_id = p_event) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This event is already posted';
  END IF;
  SELECT id, status INTO v_period, v_status FROM periods
    WHERE v_date BETWEEN start_date AND end_date FOR SHARE;
  IF v_period IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'No financial period covers this date';
  END IF;
  IF v_status <> 'open' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'The financial period for this date is closed';
  END IF;
  SELECT COUNT(*), COALESCE(SUM(debit), 0), COALESCE(SUM(credit), 0)
    INTO v_n, v_dr, v_cr FROM posting_lines WHERE batch = p_batch;
  IF v_n < 2 OR v_dr <> v_cr OR v_dr <= 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'A journal needs at least two lines with equal total debits and credits';
  END IF;
  SELECT COUNT(*) INTO v_valid FROM posting_lines s JOIN accounts a ON a.id = s.account_id
    WHERE s.batch = p_batch AND a.active = 1 AND a.postable = 1
      AND ((s.debit > 0 AND s.credit = 0) OR (s.credit > 0 AND s.debit = 0))
      AND (a.control NOT IN ('receivable', 'payable', 'advance') OR s.counterparty_id IS NOT NULL);
  IF v_valid <> v_n THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Each line needs one positive side, an active posting account and a counterparty on control accounts';
  END IF;
  INSERT INTO journal_entries(event_id, period_id, effective_date, posted_by, posted_at, total)
    VALUES (p_event, v_period, v_date, v_actor, UTC_TIMESTAMP(6), v_dr);
  SET v_entry = LAST_INSERT_ID();
  INSERT INTO journal_lines(entry_id, line_no, account_id, debit, credit, counterparty_id,
      project_id, category_id, due_date, cash_flow, memo)
    SELECT v_entry, line_no, account_id, debit, credit, counterparty_id, project_id,
      category_id, due_date, cash_flow, memo
    FROM posting_lines WHERE batch = p_batch ORDER BY line_no;
  DELETE FROM posting_lines WHERE batch = p_batch;
  SELECT v_entry AS entry_id;
END"""

CLOSE_PERIOD = """CREATE PROCEDURE close_period(IN p_period INT, IN p_actor INT, IN p_checks JSON)
SQL SECURITY DEFINER
BEGIN
  DECLARE v_status VARCHAR(8) DEFAULT NULL;
  DECLARE v_start DATE;
  SELECT status, start_date INTO v_status, v_start FROM periods WHERE id = p_period FOR UPDATE;
  IF v_status IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unknown financial period';
  END IF;
  IF v_status <> 'open' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This period is already closed';
  END IF;
  IF EXISTS (SELECT 1 FROM periods WHERE status = 'open' AND start_date < v_start) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Close the earlier open period first';
  END IF;
  UPDATE periods SET status = 'closed', closed_by = p_actor, closed_at = UTC_TIMESTAMP(), checks = p_checks
    WHERE id = p_period;
END"""


def upgrade():
    bind = op.get_bind()
    meta.create_all(bind, tables=tables)
    now = datetime.utcnow().replace(microsecond=0)
    op.bulk_insert(finance_lock, [{"id": 1, "initialized": 1}])
    op.bulk_insert(number_series, [{"series": "FIN", "next": 1}])
    op.bulk_insert(
        accounts,
        [
            dict(code=c, name=n, kind=k, control=ctl, term=t, cash_flow=cf, active=a,
                 postable=True, system=s, description=d, bank_name="", account_mask="",
                 created_at=now, version=1)
            for c, n, k, ctl, t, cf, a, s, d in CHART
        ],
    )
    ids = dict(bind.execute(sa.text("SELECT code, id FROM accounts")).all())
    op.bulk_insert(
        categories,
        [
            dict(code=c, name=n, account_id=ids[a], misc=m, active=True,
                 description="Requires a description and a receipt or documented exception." if m else "",
                 version=1)
            for c, n, a, m in CATEGORIES
        ],
    )
    op.execute(POST_ENTRY)
    op.execute(CLOSE_PERIOD)
    for table_name, message in IMMUTABLE.items():
        for when in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table_name}_no_{when.lower()} BEFORE {when} ON {table_name} "
                f"FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '{message}'"
            )
    op.execute(
        "CREATE TRIGGER periods_closed_final BEFORE UPDATE ON periods FOR EACH ROW "
        "BEGIN IF OLD.status = 'closed' THEN "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Closed periods cannot be reopened or changed'; "
        "END IF; END"
    )
    op.execute(
        "CREATE TRIGGER periods_no_delete BEFORE DELETE ON periods FOR EACH ROW "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Financial periods cannot be deleted'"
    )
    op.execute(
        "CREATE TRIGGER bank_statements_final BEFORE UPDATE ON bank_statements FOR EACH ROW "
        "BEGIN IF OLD.status = 'finalized' THEN "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'A finalized reconciliation cannot change'; "
        "END IF; END"
    )


def downgrade():
    bind = op.get_bind()
    recorded = bind.execute(sa.text("SELECT COUNT(*) FROM finance_events")).scalar()
    requests = bind.execute(sa.text("SELECT COUNT(*) FROM expense_requests")).scalar()
    if recorded or requests:
        raise RuntimeError(
            "Financial records exist. Archive them with an explicit migration before removing Phase 4."
        )
    for table_name in IMMUTABLE:
        for when in ("update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS {table_name}_no_{when}")
    for name in ("periods_closed_final", "periods_no_delete", "bank_statements_final"):
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    op.execute("DROP PROCEDURE IF EXISTS post_entry")
    op.execute("DROP PROCEDURE IF EXISTS close_period")
    meta.drop_all(bind, tables=tables)
