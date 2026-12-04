"""Empty the finance books of the isolated TEST schema only.

Used by the accounting tests and the browser suite so worked examples start from
known balances. Ledger tables reject DELETE through triggers, so this truncates them
with the test migration account. It refuses to run against any other schema.
"""

from sqlalchemy import text

SEEDED_ACCOUNTS = "('1000','1010','1100','1150','1200','1500','2000','2100','2200','3000','3100','4000','4100','5000','6100','6200','6300','6400','6500','6600','6900')"
SEEDED_CATEGORIES = "('SUBS','HOST','PROF','MKT','OFFICE','TRAVEL','BANK','SUBCON','MISC','MISC-COUR','MISC-MEAL','MISC-PRINT')"
LEDGER = [
    "opening_reviews", "advance_history_issues", "report_snapshots", "payment_allocations", "payments", "document_events", "document_lines", "documents",
    "recon_members", "recon_matches", "bank_lines", "bank_statements", "finance_files",
    "settlements", "prepaid_schedules", "journal_lines", "journal_entries", "posting_lines",
    "finance_events", "request_events", "expense_requests", "renewal_reminders",
    "subscriptions", "counterparties", "periods",
]


def wipe(engine):
    with engine.connect() as db:
        schema = db.scalar(text("SELECT DATABASE()"))
        if not str(schema).endswith("_test"):
            raise RuntimeError("Refusing to reset finance data outside the test schema")
        db.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for t in LEDGER:
            db.execute(text(f"TRUNCATE TABLE {t}"))
        db.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        db.execute(text("UPDATE number_series SET next=1"))
        db.execute(text(f"DELETE FROM expense_categories WHERE code NOT IN {SEEDED_CATEGORIES}"))
        db.execute(text(f"DELETE FROM accounts WHERE code NOT IN {SEEDED_ACCOUNTS}"))
        db.execute(text("UPDATE company_profile SET bank_account_name='', bank_name='', bank_account_no='', bank_iban='', bank_swift='', bank_routing='', phone='', email='', address='', tax_number='' WHERE id=1"))
        db.execute(text("UPDATE finance_seat SET holder=1 WHERE id=1"))
        db.commit()
    # Cached PDFs belong to the documents just removed; ids are reused after TRUNCATE.
    import shutil
    from backend.config import DOCUMENTS

    if DOCUMENTS.name == "test":
        shutil.rmtree(DOCUMENTS, ignore_errors=True)
