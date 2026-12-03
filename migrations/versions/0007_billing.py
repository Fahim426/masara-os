"""Phase 5: quotations, invoices, payments, receipts and credit notes.

Additive. Creates billing tables from the frozen ``billing_v7`` snapshot, seeds the
single company-profile row with neutral defaults (no bank or tax details), and
installs triggers that keep issued documents immutable. Posting still goes only
through the Phase 4 ``post_entry`` routine.

Downgrade succeeds only while no document or payment exists.
"""

from datetime import datetime
from alembic import op
import sqlalchemy as sa
from migrations.billing_v7 import meta, tables, company_profile

revision = "0007"
down_revision = "0006"

QUOTE_TERMS = "\n".join(
    [
        "Prices are in UAE Dirhams (AED). This quotation is valid until the date shown.",
        "Payment terms are as agreed in writing before work begins.",
        "The price covers the scope above. Additional work is quoted separately.",
        "Third-party charges, where listed, are billed at actual cost.",
        "Deliverables belong to the client once the invoice is paid in full.",
    ]
)
INVOICE_TERMS = "\n".join(
    [
        "Prices are in UAE Dirhams (AED).",
        "Please quote the invoice number with your payment.",
        "Payment is due by the date shown. Overdue balances may pause delivery.",
    ]
)

GUARD = (
    "CREATE TRIGGER documents_issued_guard BEFORE UPDATE ON documents FOR EACH ROW "
    "BEGIN IF OLD.status <> 'draft' AND (NOT (OLD.number <=> NEW.number) OR OLD.kind <> NEW.kind "
    "OR OLD.total <> NEW.total OR OLD.amount_due <> NEW.amount_due OR OLD.currency <> NEW.currency "
    "OR NOT (OLD.snapshot <=> NEW.snapshot) OR NOT (OLD.snapshot_hash <=> NEW.snapshot_hash) "
    "OR NOT (OLD.issue_date <=> NEW.issue_date) OR NOT (OLD.due_date <=> NEW.due_date) "
    "OR (OLD.client_id IS NOT NULL AND NOT (OLD.client_id <=> NEW.client_id)) OR (OLD.counterparty_id IS NOT NULL AND NOT (OLD.counterparty_id <=> NEW.counterparty_id)) "
    "OR (OLD.event_id IS NOT NULL AND NOT (OLD.event_id <=> NEW.event_id))) THEN "
    "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Issued documents are immutable. Revise or credit them instead'; "
    "END IF; END"
)


def upgrade():
    bind = op.get_bind()
    meta.create_all(bind, tables=tables)
    op.bulk_insert(
        company_profile,
        [
            dict(
                id=1, legal_name="Masara AI", trade_name="Masara AI", tagline="", address="",
                city="Dubai", country="United Arab Emirates", phone="", email="", website="masaraai.com",
                tax_number="", bank_account_name="", bank_name="", bank_account_no="", bank_iban="",
                bank_swift="", bank_routing="", quote_prefix="MAS-Q", invoice_prefix="MAS-INV",
                receipt_prefix="MAS-RC", credit_prefix="MAS-CN", quote_valid_days=14,
                payment_terms_days=14, quote_terms=QUOTE_TERMS, invoice_terms=INVOICE_TERMS,
                footer_text="Dubai · United Arab Emirates", updated_at=datetime.utcnow().replace(microsecond=0),
                updated_by=None, version=1,
            )
        ],
    )
    op.execute(GUARD)
    op.execute(
        "CREATE TRIGGER documents_no_delete BEFORE DELETE ON documents FOR EACH ROW "
        "BEGIN IF OLD.status <> 'draft' THEN "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Issued documents cannot be deleted'; END IF; END"
    )
    for when in ("INSERT", "UPDATE", "DELETE"):
        ref = "NEW" if when == "INSERT" else "OLD"
        op.execute(
            f"CREATE TRIGGER document_lines_frozen_{when.lower()} BEFORE {when} ON document_lines FOR EACH ROW "
            f"BEGIN IF (SELECT status FROM documents WHERE id = {ref}.document_id) <> 'draft' THEN "
            "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Lines of an issued document are immutable'; END IF; END"
        )
    for name in ("payments", "payment_allocations", "document_events"):
        for when in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {name}_no_{when.lower()} BEFORE {when} ON {name} FOR EACH ROW "
                "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Billing history is append-only'"
            )


def downgrade():
    bind = op.get_bind()
    n = bind.execute(sa.text("SELECT (SELECT COUNT(*) FROM documents) + (SELECT COUNT(*) FROM payments)")).scalar()
    if n:
        raise RuntimeError("Billing documents exist. Archive them with an explicit migration before removing Phase 5.")
    for t in ("documents_issued_guard", "documents_no_delete"):
        op.execute(f"DROP TRIGGER IF EXISTS {t}")
    for when in ("insert", "update", "delete"):
        op.execute(f"DROP TRIGGER IF EXISTS document_lines_frozen_{when}")
    for name in ("payments", "payment_allocations", "document_events"):
        for when in ("update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS {name}_no_{when}")
    meta.drop_all(bind, tables=list(reversed(tables)))
