"""Rule-level integrity after the independent Phase 7 verification.

Additive except for replaced routines and triggers (previous bodies are restored on downgrade).
No posted financial record is rewritten.

* finance_events: ``bank_reference`` (the external bank or voucher reference used for cross-route
  duplicate detection) and a wider ``treatment`` so a reversal can carry any original kind.
* report_snapshots: the immutable data behind a report preview, so an export renders exactly
  what was previewed.
* Advances become open items: every existing advance debit (application, credit, recognition) is
  allocated FIFO to the advance credits it consumed. New debits are allocated by the application.
* post_entry, close_period and the settlement trigger accept an actor only when the connection
  carries a live, fully verified session of that same founder who holds the finance seat
  (``@masara_session``: the raw session cookie, matched by digest). Each first takes the finance
  lock; settlements are refused in closed or missing periods.
* documents_issued_guard: per-kind lifecycle; a void needs the posted reversal; every commercial
  field is frozen after issue; a recorded PDF digest is never replaced.
"""

from decimal import Decimal
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"


def has_column(table, column):
    return bool(op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=:t AND column_name=:c"),
        {"t": table, "c": column},
    ).scalar())


def has_table(table):
    return bool(op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=:t"), {"t": table}
    ).scalar())


OLD_SEAT = """  IF NOT EXISTS (SELECT 1 FROM finance_seat s JOIN users u ON u.id = s.holder
                 WHERE s.id = 1 AND s.holder = {actor} AND u.active = 1 AND u.founder = 1) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only the designated finance founder can post or close';
  END IF;"""

BOUND = """  BEGIN
    DECLARE v_lock INT;
    SELECT id INTO v_lock FROM finance_lock WHERE id = 1 FOR UPDATE;
  END;
  IF NOT EXISTS (SELECT 1 FROM sessions ss JOIN users u ON u.id = ss.user_id JOIN finance_seat fs ON fs.id = 1 AND fs.holder = ss.user_id
                 WHERE ss.digest = SHA2(@masara_session, 256) AND ss.user_id = {actor} AND ss.stage = 'full'
                   AND ss.seen > UNIX_TIMESTAMP() - 1800 AND ss.created > UNIX_TIMESTAMP() - 43200
                   AND u.active = 1 AND u.founder = 1) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '{message}';
  END IF;"""

POST_MSG = "Only the signed-in finance founder can post or close"
SETTLE_MSG = "Only the signed-in finance founder can allocate"

SETTLEMENT_GUARD = """CREATE TRIGGER settlements_authorized BEFORE INSERT ON settlements FOR EACH ROW
BEGIN
  IF NEW.amount <= 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Allocation amounts must be positive';
  END IF;
""" + BOUND.format(actor="NEW.actor", message=SETTLE_MSG) + """
  IF NOT EXISTS (SELECT 1 FROM periods p WHERE NEW.effective_date BETWEEN p.start_date AND p.end_date AND p.status = 'open') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Allocations need an open financial period';
  END IF;
END"""

OLD_SETTLEMENT_GUARD = """CREATE TRIGGER settlements_authorized BEFORE INSERT ON settlements FOR EACH ROW
BEGIN
  IF NEW.amount <= 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Allocation amounts must be positive';
  END IF;
""" + OLD_SEAT.format(actor="NEW.actor").replace("can post or close", "can allocate") + """
END"""

FROZEN = (
    "number kind group_id revision inv_type lead_id enquiry_id parent_id title reference issue_date due_date currency "
    "subtotal discount_total total prior_billed advance_applied amount_due notes terms bill_to snapshot snapshot_hash "
    "payment_id issued_by issued_at created_by created_at"
).split()
FILL_ONCE = ("client_id", "project_id", "counterparty_id", "event_id", "pdf_sha256")
ACCEPTANCE = ("accepted_by_name", "accepted_on", "accepted_note", "accepted_user")

GUARD = (
    "CREATE TRIGGER documents_issued_guard BEFORE UPDATE ON documents FOR EACH ROW BEGIN "
    "IF OLD.status = 'draft' THEN "
    "  IF NEW.status NOT IN ('draft','issued','void') THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This document status change is not allowed'; END IF; "
    "  IF NEW.status = 'issued' AND NEW.kind IN ('invoice','credit_note') AND NEW.event_id IS NULL THEN "
    "    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'An issued invoice or credit note needs its posting'; END IF; "
    "ELSE "
    "  IF NEW.status <> OLD.status AND NOT ("
    "       (OLD.kind = 'quotation' AND OLD.status = 'issued' AND NEW.status IN ('accepted','rejected','superseded')) "
    "    OR (OLD.kind = 'invoice' AND OLD.status = 'issued' AND NEW.status = 'void' "
    "        AND EXISTS (SELECT 1 FROM finance_events r WHERE r.reverses = OLD.event_id)) "
    "    OR (OLD.kind = 'receipt' AND OLD.status = 'issued' AND NEW.status = 'void' "
    "        AND EXISTS (SELECT 1 FROM payments pm JOIN finance_events r ON r.reverses = pm.event_id WHERE pm.id = OLD.payment_id))) THEN "
    "    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This document status change is not allowed'; END IF; "
    "  IF " + " OR ".join(f"NOT (OLD.{c} <=> NEW.{c})" for c in FROZEN)
    + " OR " + " OR ".join(f"(OLD.{c} IS NOT NULL AND NOT (OLD.{c} <=> NEW.{c}))" for c in FILL_ONCE) + " THEN "
    "    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Issued documents are immutable. Revise or credit them instead'; END IF; "
    "  IF (" + " OR ".join(f"NOT (OLD.{c} <=> NEW.{c})" for c in ACCEPTANCE) + ") AND NOT (OLD.status = 'issued' AND NEW.status = 'accepted') THEN "
    "    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Acceptance details are recorded once, on acceptance'; END IF; "
    "  IF NOT (OLD.closed_reason <=> NEW.closed_reason) AND NEW.status = OLD.status THEN "
    "    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'A closing reason is recorded with its status change'; END IF; "
    "END IF; END"
)


def routine_body(name):
    return op.get_bind().execute(sa.text(f"SHOW CREATE PROCEDURE {name}")).first()[2]


def replace_routine(name, old, new):
    body = routine_body(name)
    assert old in body, f"{name} does not contain the expected block"
    body = body.replace(old, new, 1)
    op.execute(f"DROP PROCEDURE {name}")
    op.execute("CREATE " + body[body.index("PROCEDURE"):])


def allocate_legacy_advances(bind):
    """FIFO-allocate every unallocated advance debit to the customer's earlier advance credits."""
    adv = bind.execute(sa.text("SELECT id FROM accounts WHERE control = 'advance'")).scalars().all()
    holder = bind.execute(sa.text("SELECT holder FROM finance_seat WHERE id = 1")).scalar()
    if not adv or holder is None:
        return
    rows = bind.execute(sa.text(
        "SELECT l.id, l.counterparty_id, l.debit, l.credit, e.effective_date, e.event_id FROM journal_lines l "
        "JOIN journal_entries e ON e.id = l.entry_id WHERE l.account_id IN :a ORDER BY e.effective_date, l.id"
    ).bindparams(sa.bindparam("a", expanding=True)), {"a": adv}).mappings().all()
    used = {}
    for r in bind.execute(sa.text(
        "SELECT debit_line, credit_line, SUM(IF(reverses IS NULL, amount, -amount)) a FROM settlements GROUP BY debit_line, credit_line"
    )).mappings():
        used[r["debit_line"]] = used.get(r["debit_line"], Decimal(0)) + r["a"]
        used[r["credit_line"]] = used.get(r["credit_line"], Decimal(0)) + r["a"]
    credits = [dict(r, left=r["credit"] - used.get(r["id"], 0)) for r in rows if r["credit"] > 0]
    unresolved = Decimal(0)
    for d in (r for r in rows if r["debit"] > 0):
        need = d["debit"] - used.get(d["id"], 0)
        for c in credits:
            if need <= 0:
                break
            if c["counterparty_id"] != d["counterparty_id"] or c["left"] <= 0:
                continue
            take = min(need, c["left"])
            bind.execute(sa.text(
                "INSERT INTO settlements(debit_line, credit_line, amount, effective_date, event_id, actor, created_at) "
                "VALUES (:d, :c, :a, :t, :e, :u, UTC_TIMESTAMP())"
            ), {"d": d["id"], "c": c["id"], "a": take, "t": max(d["effective_date"], c["effective_date"]), "e": d["event_id"], "u": holder})
            c["left"] -= take
            need -= take
        unresolved += max(need, Decimal(0))
    if unresolved:
        print(f"WARNING: AED {unresolved} of advance debits had no earlier advance credit to allocate. Review the advance control account.")


def upgrade():
    bind = op.get_bind()
    if not has_column("finance_events", "bank_reference"):
        op.add_column("finance_events", sa.Column("bank_reference", sa.String(80), nullable=True))
    op.alter_column("finance_events", "treatment", type_=sa.String(24), existing_type=sa.String(16),
                    existing_nullable=False, existing_server_default="")
    if not has_table("report_snapshots"):
        op.create_table(
            "report_snapshots",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("token", sa.String(64), nullable=False, unique=True),
            sa.Column("kind", sa.String(40), nullable=False),
            sa.Column("params", sa.JSON, nullable=False),
            sa.Column("data", sa.JSON, nullable=False),
            sa.Column("digest", sa.String(64), nullable=False),
            sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )
    allocate_legacy_advances(bind)
    replace_routine("post_entry", OLD_SEAT.format(actor="v_actor"), BOUND.format(actor="v_actor", message=POST_MSG))
    replace_routine("close_period", OLD_SEAT.format(actor="p_actor"), BOUND.format(actor="p_actor", message=POST_MSG))
    op.execute("DROP TRIGGER IF EXISTS settlements_authorized")
    op.execute(SETTLEMENT_GUARD)
    op.execute("DROP TRIGGER IF EXISTS documents_issued_guard")
    op.execute(GUARD)


def downgrade():
    import runpy
    from pathlib import Path

    previous = type("Previous", (), runpy.run_path(str(Path(__file__).with_name("0009_phase7_security.py"))))
    op.execute("DROP TRIGGER IF EXISTS documents_issued_guard")
    op.execute(previous.GUARD)
    op.execute("DROP TRIGGER IF EXISTS settlements_authorized")
    op.execute(OLD_SETTLEMENT_GUARD)
    replace_routine("close_period", BOUND.format(actor="p_actor", message=POST_MSG), OLD_SEAT.format(actor="p_actor"))
    replace_routine("post_entry", BOUND.format(actor="v_actor", message=POST_MSG), OLD_SEAT.format(actor="v_actor"))
    op.drop_table("report_snapshots")
