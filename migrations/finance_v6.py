"""Frozen Phase 4 finance definitions created by revision 0006.

Do not edit after 0006 is applied. Later revisions add explicit operations.

Posted records (events, journals, settlements) are append-only. The runtime
account may read journals but cannot write them: the ``post_entry`` routine
created by 0006 is the only path that inserts journal entries and lines.
"""

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.mysql import DATETIME, MEDIUMBLOB

meta = MetaData()
for name in ("users", "parties", "projects"):
    Table(name, meta, Column("id", Integer, primary_key=True))

MONEY = Numeric(18, 2)


def table(name, *cols, **kw):
    return Table(
        name,
        meta,
        Column("id", Integer, primary_key=True),
        *cols,
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        **kw,
    )


def fk(name, target, required=False, unique=False):
    return Column(
        name,
        Integer,
        ForeignKey(target + ".id"),
        nullable=not required,
        index=not unique,
        unique=unique or None,
    )


def text(name, length=180, required=True):
    return Column(name, String(length), nullable=not required, server_default="" if required else None)


def money(name, required=True):
    return Column(name, MONEY, nullable=not required)


def version():
    return Column("version", Integer, nullable=False, server_default="1")


finance_lock = table("finance_lock", Column("initialized", Integer, nullable=False, server_default="0"))

number_series = Table(
    "number_series",
    meta,
    Column("series", String(20), primary_key=True),
    Column("next", Integer, nullable=False),
    mysql_engine="InnoDB",
)

accounts = table(
    "accounts",
    Column("code", String(10), nullable=False, unique=True),
    text("name", 120),
    # asset, liability, equity, income, expense
    text("kind", 12),
    # none, cash, bank, receivable, payable, advance, tax, prepaid
    Column("control", String(12), nullable=False, server_default="none"),
    # current or non_current (balance sheet presentation)
    Column("term", String(12), nullable=False, server_default="current"),
    # Cash-flow class of a cash movement whose counterpart is this account.
    Column("cash_flow", String(12), nullable=False, server_default="operating"),
    Column("active", Boolean, nullable=False, server_default="1"),
    Column("postable", Boolean, nullable=False, server_default="1"),
    Column("system", Boolean, nullable=False, server_default="0"),
    text("description", 500),
    text("bank_name", 120),
    # Last four characters only. Full account numbers are never stored.
    text("account_mask", 8),
    Column("created_at", DateTime, nullable=False),
    version(),
    CheckConstraint("kind in ('asset','liability','equity','income','expense')", name="ck_account_kind"),
    CheckConstraint(
        "control in ('none','cash','bank','receivable','payable','advance','tax','prepaid')",
        name="ck_account_control",
    ),
    CheckConstraint("cash_flow in ('operating','investing','financing')", name="ck_account_cash_flow"),
)

periods = table(
    "periods",
    Column("start_date", Date, nullable=False, unique=True),
    Column("end_date", Date, nullable=False, unique=True),
    Column("status", String(8), nullable=False, server_default="open"),
    fk("closed_by", "users"),
    Column("closed_at", DateTime),
    Column("checks", JSON),
    CheckConstraint("status in ('open','closed')", name="ck_period_status"),
    CheckConstraint("end_date >= start_date", name="ck_period_dates"),
)

counterparties = table(
    "counterparties",
    # customer, supplier or claimant (a founder reimbursed for a personal payment)
    text("kind", 12),
    text("name", 180),
    fk("client_id", "parties", unique=True),
    fk("user_id", "users", unique=True),
    text("email", 180),
    text("notes", 1000),
    Column("active", Boolean, nullable=False, server_default="1"),
    Column("created_at", DateTime, nullable=False),
    UniqueConstraint("kind", "name", name="uq_counterparty_name"),
    CheckConstraint("kind in ('customer','supplier','claimant')", name="ck_counterparty_kind"),
)

categories = table(
    "expense_categories",
    Column("code", String(12), nullable=False, unique=True),
    text("name", 120),
    fk("account_id", "accounts", True),
    Column("misc", Boolean, nullable=False, server_default="0"),
    Column("active", Boolean, nullable=False, server_default="1"),
    text("description", 500),
    version(),
)

subscriptions = table(
    "subscriptions",
    text("name", 160),
    text("vendor", 160),
    fk("category_id", "expense_categories", True),
    # Estimated cost per billing cycle. Never a transaction.
    money("amount"),
    # monthly, quarterly, semiannual, annual
    text("cadence", 12),
    Column("renewal_date", Date, nullable=False, index=True),
    Column("auto_renew", Boolean, nullable=False, server_default="0"),
    Column("status", String(10), nullable=False, server_default="active"),
    fk("owner_id", "users", True),
    fk("project_id", "projects"),
    text("notes", 1000),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
    version(),
    CheckConstraint("amount >= 0", name="ck_subscription_amount"),
    CheckConstraint("cadence in ('monthly','quarterly','semiannual','annual')", name="ck_subscription_cadence"),
    CheckConstraint("status in ('active','paused','cancelled')", name="ck_subscription_status"),
)

renewal_reminders = table(
    "renewal_reminders",
    fk("subscription_id", "subscriptions", True),
    Column("renewal_date", Date, nullable=False),
    Column("offset_days", Integer, nullable=False),
    Column("due_on", Date, nullable=False, index=True),
    Column("created_at", DateTime, nullable=False),
    UniqueConstraint("subscription_id", "renewal_date", "offset_days", name="uq_renewal_reminder"),
    CheckConstraint("offset_days in (30,15,7,1)", name="ck_reminder_offset"),
)

expense_requests = table(
    "expense_requests",
    fk("claimant_id", "users", True),
    # draft, submitted, returned, approved, rejected, recorded, withdrawn
    Column("status", String(10), nullable=False, server_default="draft", index=True),
    text("title", 160),
    text("description", 2000),
    money("amount"),
    Column("expense_date", Date, nullable=False),
    fk("category_id", "expense_categories", True),
    fk("project_id", "projects"),
    fk("subscription_id", "subscriptions"),
    text("supplier", 180),
    # company (supplier billed the company) or claimant (paid personally, needs reimbursement)
    Column("paid_by", String(10), nullable=False, server_default="company"),
    text("receipt_note", 500),
    fk("decided_by", "users"),
    Column("decided_at", DateTime),
    text("decision_note", 1000),
    Column("event_id", Integer, index=True),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
    version(),
    CheckConstraint("amount > 0", name="ck_request_amount"),
    CheckConstraint("paid_by in ('company','claimant')", name="ck_request_paid_by"),
)

request_events = table(
    "request_events",
    fk("request_id", "expense_requests", True),
    fk("actor", "users", True),
    text("action", 24),
    text("note", 1000),
    Column("at", DateTime, nullable=False),
)

events = table(
    "finance_events",
    Column("number", String(20), nullable=False, unique=True),
    # income, expense, receipt, payment, transfer, journal, opening, recognition,
    # prepaid_recognition, reversal. Phase 5 adds invoice, credit_note, refund.
    text("kind", 24),
    Column("effective_date", Date, nullable=False, index=True),
    text("description", 500),
    # External business reference: supplier bill number, bank transaction reference.
    text("reference", 80),
    # Business uniqueness independent of the idempotency key (NULL when not applicable).
    Column("dedupe_key", String(190), unique=True),
    fk("counterparty_id", "counterparties"),
    fk("project_id", "projects"),
    fk("cash_account_id", "accounts"),
    fk("category_id", "expense_categories"),
    money("amount"),
    # earned, receivable, advance, paid, payable, prepaid, ...
    text("treatment", 16),
    Column("due_date", Date),
    Column("reverses", Integer, ForeignKey("finance_events.id"), unique=True),
    fk("request_id", "expense_requests"),
    fk("subscription_id", "subscriptions"),
    # Phase 5 hook: originating commercial document (e.g. invoice, credit_note).
    Column("source_type", String(24)),
    Column("source_id", Integer),
    fk("prepared_by", "users", True),
    Column("posted_at", DateTime, nullable=False),
    Column("payload", JSON),
    UniqueConstraint("source_type", "source_id", name="uq_event_source"),
    CheckConstraint("amount >= 0", name="ck_event_amount"),
)

posting_lines = table(
    "posting_lines",
    Column("batch", String(36), nullable=False, index=True),
    Column("line_no", Integer, nullable=False),
    Column("account_id", Integer, nullable=False),
    money("debit"),
    money("credit"),
    Column("counterparty_id", Integer),
    Column("project_id", Integer),
    Column("category_id", Integer),
    Column("due_date", Date),
    Column("cash_flow", String(12)),
    text("memo", 300),
)

entries = table(
    "journal_entries",
    fk("event_id", "finance_events", True, unique=True),
    fk("period_id", "periods", True),
    Column("effective_date", Date, nullable=False, index=True),
    fk("posted_by", "users", True),
    Column("posted_at", DATETIME(fsp=6), nullable=False),
    money("total"),
)

lines = table(
    "journal_lines",
    fk("entry_id", "journal_entries", True),
    Column("line_no", Integer, nullable=False),
    fk("account_id", "accounts", True),
    money("debit"),
    money("credit"),
    fk("counterparty_id", "counterparties"),
    fk("project_id", "projects"),
    fk("category_id", "expense_categories"),
    Column("due_date", Date),
    # operating, investing, financing, internal or opening on cash and bank lines.
    Column("cash_flow", String(12)),
    text("memo", 300),
    UniqueConstraint("entry_id", "line_no", name="uq_journal_line"),
    CheckConstraint("debit >= 0 and credit >= 0", name="ck_line_positive"),
    CheckConstraint("(debit > 0 and credit = 0) or (credit > 0 and debit = 0)", name="ck_line_one_side"),
    Index("ix_journal_lines_party", "counterparty_id", "account_id", "entry_id"),
)

settlements = table(
    "settlements",
    fk("debit_line", "journal_lines", True),
    fk("credit_line", "journal_lines", True),
    money("amount"),
    Column("effective_date", Date, nullable=False),
    fk("event_id", "finance_events"),
    Column("reverses", Integer, ForeignKey("settlements.id"), unique=True),
    fk("actor", "users", True),
    Column("created_at", DateTime, nullable=False),
    CheckConstraint("amount > 0", name="ck_settlement_amount"),
)

prepaid = table(
    "prepaid_schedules",
    fk("event_id", "finance_events", True, unique=True),
    fk("category_id", "expense_categories", True),
    fk("account_id", "accounts", True),
    fk("project_id", "projects"),
    money("total"),
    Column("start_month", Date, nullable=False),
    Column("months", Integer, nullable=False),
    CheckConstraint("months between 1 and 60", name="ck_prepaid_months"),
)

statements = table(
    "bank_statements",
    fk("account_id", "accounts", True),
    text("reference", 80),
    Column("start_date", Date, nullable=False),
    Column("end_date", Date, nullable=False),
    money("opening"),
    money("closing"),
    Column("status", String(10), nullable=False, server_default="open"),
    fk("imported_by", "users", True),
    Column("imported_at", DateTime, nullable=False),
    fk("finalized_by", "users"),
    Column("finalized_at", DateTime),
    Column("summary", JSON),
    UniqueConstraint("account_id", "reference", name="uq_statement_ref"),
    CheckConstraint("status in ('open','finalized')", name="ck_statement_status"),
)

bank_lines = table(
    "bank_lines",
    fk("statement_id", "bank_statements", True),
    fk("account_id", "accounts", True),
    Column("seq", Integer, nullable=False),
    Column("value_date", Date, nullable=False),
    text("description", 300),
    text("reference", 80),
    Column("amount", MONEY, nullable=False),
    UniqueConstraint("statement_id", "seq", name="uq_bank_line"),
    CheckConstraint("amount <> 0", name="ck_bank_line_amount"),
)

matches = table(
    "recon_matches",
    fk("statement_id", "bank_statements", True),
    fk("created_by", "users", True),
    Column("created_at", DateTime, nullable=False),
    Column("released_at", DateTime),
    fk("released_by", "users"),
)

match_members = table(
    "recon_members",
    fk("match_id", "recon_matches", True),
    fk("bank_line_id", "bank_lines"),
    fk("cash_line_id", "journal_lines"),
    # 'b<id>' or 'c<id>' while the match is active, NULL once released.
    Column("active_key", String(24), unique=True),
    CheckConstraint(
        "(bank_line_id is null) <> (cash_line_id is null)", name="ck_member_one_side"
    ),
)

files = table(
    "finance_files",
    fk("request_id", "expense_requests"),
    fk("event_id", "finance_events"),
    text("name", 180),
    Column("sha256", String(64), nullable=False),
    Column("content", MEDIUMBLOB, nullable=False),
    fk("uploaded_by", "users", True),
    Column("at", DateTime, nullable=False),
    CheckConstraint("(request_id is null) <> (event_id is null)", name="ck_file_parent"),
)

tables = [
    finance_lock,
    number_series,
    accounts,
    periods,
    counterparties,
    categories,
    subscriptions,
    renewal_reminders,
    expense_requests,
    request_events,
    events,
    posting_lines,
    entries,
    lines,
    settlements,
    prepaid,
    statements,
    bank_lines,
    matches,
    match_members,
    files,
]
