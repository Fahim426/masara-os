"""Frozen Phase 5 billing definitions created by revision 0007.

Do not edit after 0007 is applied. Later revisions add explicit operations.

Documents are quotations, invoices, receipts and credit notes. Drafts are
editable. Once issued, a document's number, lines, totals and snapshot are
immutable (enforced by triggers). Only workflow status fields may change.
"""

from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import LONGTEXT

meta = MetaData()
for name in ("users", "parties", "projects", "leads", "enquiries", "counterparties", "accounts", "finance_events"):
    Table(name, meta, Column("id", Integer, primary_key=True))

MONEY = Numeric(18, 2)
OPT = dict(nullable=True)


def txt(name, length=180):
    return Column(name, String(length), nullable=False, server_default="")


def ref(name, target, nullable=True):
    return Column(name, Integer, ForeignKey(target + ".id"), nullable=nullable, index=True)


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


company_profile = table(
    "company_profile",
    txt("legal_name"),
    txt("trade_name"),
    txt("tagline"),
    txt("address", 500),
    txt("city", 100),
    txt("country", 100),
    txt("phone", 60),
    txt("email", 180),
    txt("website", 180),
    txt("tax_number", 60),
    txt("bank_account_name"),
    txt("bank_name"),
    txt("bank_account_no", 60),
    txt("bank_iban", 60),
    txt("bank_swift", 40),
    txt("bank_routing", 40),
    txt("quote_prefix", 20),
    txt("invoice_prefix", 20),
    txt("receipt_prefix", 20),
    txt("credit_prefix", 20),
    Column("quote_valid_days", Integer, nullable=False, server_default="14"),
    Column("payment_terms_days", Integer, nullable=False, server_default="14"),
    Column("quote_terms", LONGTEXT, nullable=False),
    Column("invoice_terms", LONGTEXT, nullable=False),
    txt("footer_text", 200),
    Column("updated_at", DateTime, nullable=True),
    ref("updated_by", "users"),
    Column("version", Integer, nullable=False, server_default="1"),
)

documents = table(
    "documents",
    Column("kind", String(12), nullable=False),
    Column("number", String(40), nullable=True),
    Column("group_id", Integer, nullable=True, index=True),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column("status", String(12), nullable=False, server_default="draft"),
    Column("inv_type", String(12), nullable=True),
    ref("client_id", "parties"),
    ref("lead_id", "leads"),
    ref("enquiry_id", "enquiries"),
    ref("project_id", "projects"),
    ref("parent_id", "documents"),
    ref("counterparty_id", "counterparties"),
    txt("title"),
    txt("reference", 80),
    Column("issue_date", Date, nullable=True),
    Column("due_date", Date, nullable=True),
    Column("currency", String(3), nullable=False, server_default="AED"),
    Column("subtotal", MONEY, nullable=False, server_default="0"),
    Column("discount_total", MONEY, nullable=False, server_default="0"),
    Column("total", MONEY, nullable=False, server_default="0"),
    Column("prior_billed", MONEY, nullable=False, server_default="0"),
    Column("advance_applied", MONEY, nullable=False, server_default="0"),
    Column("amount_due", MONEY, nullable=False, server_default="0"),
    Column("notes", LONGTEXT, nullable=False),
    Column("terms", LONGTEXT, nullable=False),
    Column("bill_to", JSON, nullable=True),
    Column("snapshot", JSON, nullable=True),
    Column("snapshot_hash", String(64), nullable=True),
    Column("pdf_sha256", String(64), nullable=True),
    ref("event_id", "finance_events"),
    Column("payment_id", Integer, nullable=True, index=True),
    txt("accepted_by_name"),
    Column("accepted_on", Date, nullable=True),
    Column("accepted_note", String(500), nullable=False, server_default=""),
    ref("accepted_user", "users"),
    Column("closed_reason", String(500), nullable=False, server_default=""),
    ref("issued_by", "users"),
    Column("issued_at", DateTime, nullable=True),
    ref("created_by", "users"),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
    Column("version", Integer, nullable=False, server_default="1"),
    UniqueConstraint("kind", "number", name="uq_documents_kind_number"),
    UniqueConstraint("event_id", name="uq_documents_event"),
    Index("ix_documents_kind_status", "kind", "status"),
)

document_lines = table(
    "document_lines",
    Column("document_id", Integer, ForeignKey("documents.id"), nullable=False, index=True),
    Column("position", Integer, nullable=False),
    txt("title"),
    Column("description", LONGTEXT, nullable=False),
    Column("quantity", Numeric(12, 3), nullable=False, server_default="1"),
    Column("rate", MONEY, nullable=False, server_default="0"),
    Column("discount_kind", String(16), nullable=False, server_default="none"),
    Column("discount_value", MONEY, nullable=False, server_default="0"),
    Column("gross", MONEY, nullable=False, server_default="0"),
    Column("net", MONEY, nullable=False, server_default="0"),
)

payments = table(
    "payments",
    Column("number", String(40), nullable=False, unique=True),
    ref("counterparty_id", "counterparties", False),
    ref("client_id", "parties"),
    ref("cash_account_id", "accounts", False),
    Column("amount", MONEY, nullable=False),
    Column("effective_date", Date, nullable=False),
    Column("method", String(20), nullable=False, server_default="bank"),
    txt("reference", 80),
    Column("note", String(500), nullable=False, server_default=""),
    Column("event_id", Integer, ForeignKey("finance_events.id"), nullable=False, unique=True),
    Column("advance_amount", MONEY, nullable=False, server_default="0"),
    ref("document_id", "documents"),
    ref("created_by", "users"),
    Column("created_at", DateTime, nullable=False),
)

payment_allocations = table(
    "payment_allocations",
    Column("payment_id", Integer, ForeignKey("payments.id"), nullable=False, index=True),
    Column("document_id", Integer, ForeignKey("documents.id"), nullable=False, index=True),
    Column("amount", MONEY, nullable=False),
    Column("settlement_id", Integer, nullable=True),
)

document_events = table(
    "document_events",
    Column("document_id", Integer, ForeignKey("documents.id"), nullable=False, index=True),
    ref("actor", "users"),
    Column("kind", String(30), nullable=False),
    Column("summary", String(500), nullable=False),
    Column("at", DateTime, nullable=False),
)

tables = [company_profile, documents, document_lines, payments, payment_allocations, document_events]
