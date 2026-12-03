"""Phase 7 security and integrity remediation.

Additive except for replaced routines and triggers (their previous bodies are restored on
downgrade). No posted financial record is rewritten.

* users: two-factor state (encrypted TOTP secret, pending enrolment, replay step, hashed
  recovery codes), a credential epoch that invalidates recovery tokens on every credential
  change, and an activation timestamp.
* sessions: ``stage`` (``mfa`` until the second factor is verified, then ``full``) and
  ``verified_at`` for recent-authentication checks.
* identity_tokens: ``purpose`` (reset or activate) and the epoch they were issued for.
* audit_events: ``target`` and ``detail`` for context.
* crm_files / project_files: SHA-256 of the stored bytes (backfilled) for verified downloads.
* Routines: recovery and activation redeem only at the current epoch; a password change bumps
  the epoch, removes every recovery token and every session (the caller issues a fresh one);
  ``touch_session`` lets the business account refresh activity without session DML.
  ``post_entry`` and ``close_period`` accept only the active finance-seat holder as actor.
* Triggers: settlements are written only for the seat holder with a positive amount; issued
  documents follow an explicit lifecycle (never back to draft) and keep kind, parentage, family
  and project; line updates are checked against both the old and the new parent.
"""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"


def has_column(table, column):
    return bool(op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=:t AND column_name=:c"),
        {"t": table, "c": column},
    ).scalar())


REDEEM = """CREATE PROCEDURE redeem_reset(IN token_digest CHAR(64), IN replacement_hash VARCHAR(255))
SQL SECURITY DEFINER
BEGIN
  DECLARE target INT DEFAULT NULL;
  DECLARE why VARCHAR(12) DEFAULT NULL;
  SELECT t.user_id, t.purpose INTO target, why FROM identity_tokens t JOIN users u ON u.id = t.user_id
    WHERE t.digest = token_digest AND t.expires > UNIX_TIMESTAMP() AND t.epoch = u.credential_epoch AND u.active = 1
    FOR UPDATE;
  IF target IS NOT NULL THEN
    UPDATE users SET password_hash = replacement_hash, password_initial = 0, credential_epoch = credential_epoch + 1,
      activated_at = COALESCE(activated_at, UTC_TIMESTAMP()) WHERE id = target;
    DELETE FROM sessions WHERE user_id = target;
    DELETE FROM identity_tokens WHERE user_id = target;
    INSERT INTO audit_events(actor, action, time, target, detail)
      VALUES (target, IF(why = 'activate', 'account.activated', 'password.reset'), UNIX_TIMESTAMP(), CONCAT('user:', target), '');
  END IF;
  SELECT target IS NOT NULL AS accepted;
END"""

CHANGE = """CREATE PROCEDURE change_password(IN target INT, IN current_hash VARCHAR(255), IN replacement_hash VARCHAR(255), IN keep_session CHAR(64))
SQL SECURITY DEFINER
BEGIN
  DECLARE changed INT DEFAULT 0;
  UPDATE users SET password_hash = replacement_hash, password_initial = 0, credential_epoch = credential_epoch + 1,
      activated_at = COALESCE(activated_at, UTC_TIMESTAMP())
    WHERE id = target AND active = 1 AND password_hash = current_hash;
  SET changed = ROW_COUNT();
  IF changed = 1 THEN
    DELETE FROM sessions WHERE user_id = target;
    DELETE FROM identity_tokens WHERE user_id = target;
    INSERT INTO audit_events(actor, action, time, target, detail)
      VALUES (target, 'password.changed', UNIX_TIMESTAMP(), CONCAT('user:', target), '');
  END IF;
  SELECT changed AS changed;
END"""

TOUCH = """CREATE PROCEDURE touch_session(IN p_digest CHAR(64))
SQL SECURITY DEFINER
BEGIN
  UPDATE sessions SET seen = UNIX_TIMESTAMP() WHERE digest = p_digest;
END"""

SEAT_CHECK = """  IF NOT EXISTS (SELECT 1 FROM finance_seat s JOIN users u ON u.id = s.holder
                 WHERE s.id = 1 AND s.holder = {actor} AND u.active = 1 AND u.founder = 1) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only the designated finance founder can post or close';
  END IF;"""

SETTLEMENT_GUARD = """CREATE TRIGGER settlements_authorized BEFORE INSERT ON settlements FOR EACH ROW
BEGIN
  IF NEW.amount <= 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Allocation amounts must be positive';
  END IF;
""" + SEAT_CHECK.format(actor="NEW.actor").replace("can post or close", "can allocate") + """
END"""

GUARD = (
    "CREATE TRIGGER documents_issued_guard BEFORE UPDATE ON documents FOR EACH ROW "
    "BEGIN "
    "IF OLD.status <> 'draft' AND NEW.status <> OLD.status AND NOT (OLD.status = 'issued' AND NEW.status IN ('accepted','rejected','superseded','void')) THEN "
    "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This document status change is not allowed'; END IF; "
    "IF OLD.status <> 'draft' AND (NOT (OLD.number <=> NEW.number) OR OLD.kind <> NEW.kind OR OLD.total <> NEW.total OR OLD.amount_due <> NEW.amount_due "
    "OR OLD.currency <> NEW.currency OR NOT (OLD.snapshot <=> NEW.snapshot) OR NOT (OLD.snapshot_hash <=> NEW.snapshot_hash) "
    "OR NOT (OLD.issue_date <=> NEW.issue_date) OR NOT (OLD.due_date <=> NEW.due_date) OR NOT (OLD.parent_id <=> NEW.parent_id) "
    "OR NOT (OLD.group_id <=> NEW.group_id) OR NOT (OLD.inv_type <=> NEW.inv_type) OR NOT (OLD.prior_billed <=> NEW.prior_billed) "
    "OR NOT (OLD.advance_applied <=> NEW.advance_applied) "
    "OR (OLD.project_id IS NOT NULL AND NOT (OLD.project_id <=> NEW.project_id)) "
    "OR (OLD.client_id IS NOT NULL AND NOT (OLD.client_id <=> NEW.client_id)) OR (OLD.counterparty_id IS NOT NULL AND NOT (OLD.counterparty_id <=> NEW.counterparty_id)) "
    "OR (OLD.event_id IS NOT NULL AND NOT (OLD.event_id <=> NEW.event_id))) THEN "
    "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Issued documents are immutable. Revise or credit them instead'; "
    "END IF; END"
)
OLD_GUARD = (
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
LINES_UPDATE = (
    "CREATE TRIGGER document_lines_frozen_update BEFORE UPDATE ON document_lines FOR EACH ROW "
    "BEGIN IF (SELECT status FROM documents WHERE id = OLD.document_id) <> 'draft' "
    "OR (SELECT status FROM documents WHERE id = NEW.document_id) <> 'draft' THEN "
    "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Lines of an issued document are immutable'; END IF; END"
)
OLD_LINES_UPDATE = (
    "CREATE TRIGGER document_lines_frozen_update BEFORE UPDATE ON document_lines FOR EACH ROW "
    "BEGIN IF (SELECT status FROM documents WHERE id = OLD.document_id) <> 'draft' THEN "
    "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Lines of an issued document are immutable'; END IF; END"
)


def routine_body(name):
    """Current definition of a stored routine (to patch it in place)."""
    row = op.get_bind().execute(sa.text(f"SHOW CREATE PROCEDURE {name}")).first()
    return row[2]


def upgrade():
    for name, col in [
        ("mfa_secret", sa.Column("mfa_secret", sa.LargeBinary(128), nullable=True)),
        ("mfa_pending", sa.Column("mfa_pending", sa.LargeBinary(128), nullable=True)),
        ("mfa_enabled", sa.Column("mfa_enabled", sa.Boolean, nullable=False, server_default=sa.false())),
        ("mfa_last_step", sa.Column("mfa_last_step", sa.BigInteger, nullable=False, server_default="0")),
        ("mfa_recovery", sa.Column("mfa_recovery", sa.JSON, nullable=True)),
        ("credential_epoch", sa.Column("credential_epoch", sa.Integer, nullable=False, server_default="0")),
        ("activated_at", sa.Column("activated_at", sa.DateTime, nullable=True)),
    ]:
        if not has_column("users", name):
            op.add_column("users", col)
    op.execute("UPDATE users SET activated_at = UTC_TIMESTAMP() WHERE password_initial = 0 AND activated_at IS NULL")
    if not has_column("sessions", "stage"):
        op.add_column("sessions", sa.Column("stage", sa.String(8), nullable=False, server_default="full"))
        op.add_column("sessions", sa.Column("verified_at", sa.Integer, nullable=False, server_default="0"))
        op.execute("UPDATE sessions SET verified_at = created")
    if not has_column("identity_tokens", "purpose"):
        op.add_column("identity_tokens", sa.Column("purpose", sa.String(12), nullable=False, server_default="reset"))
        op.add_column("identity_tokens", sa.Column("epoch", sa.Integer, nullable=False, server_default="0"))
    if not has_column("audit_events", "target"):
        op.add_column("audit_events", sa.Column("target", sa.String(64), nullable=False, server_default=""))
        op.add_column("audit_events", sa.Column("detail", sa.String(255), nullable=False, server_default=""))
    for table in ("crm_files", "project_files"):
        if not has_column(table, "sha256"):
            op.add_column(table, sa.Column("sha256", sa.String(64), nullable=True))
        op.execute(f"UPDATE {table} SET sha256 = SHA2(content, 256) WHERE sha256 IS NULL")

    op.execute("DROP PROCEDURE IF EXISTS redeem_reset")
    op.execute(REDEEM)
    op.execute("DROP PROCEDURE IF EXISTS change_password")
    op.execute(CHANGE)
    op.execute("DROP PROCEDURE IF EXISTS touch_session")
    op.execute(TOUCH)

    post = routine_body("post_entry")
    anchor = "  IF EXISTS (SELECT 1 FROM journal_entries WHERE event_id = p_event) THEN"
    assert anchor in post
    post = post.replace(anchor, SEAT_CHECK.format(actor="v_actor") + "\n" + anchor, 1)
    close = routine_body("close_period")
    anchor = "  SELECT status, start_date INTO v_status, v_start FROM periods WHERE id = p_period FOR UPDATE;"
    assert anchor in close
    close = close.replace(anchor, SEAT_CHECK.format(actor="p_actor") + "\n" + anchor, 1)
    for name, body in (("post_entry", post), ("close_period", close)):
        op.execute(f"DROP PROCEDURE {name}")
        op.execute("CREATE " + body[body.index("PROCEDURE"):])

    op.execute("DROP TRIGGER IF EXISTS settlements_authorized")
    op.execute(SETTLEMENT_GUARD)
    op.execute("DROP TRIGGER IF EXISTS documents_issued_guard")
    op.execute(GUARD)
    op.execute("DROP TRIGGER IF EXISTS document_lines_frozen_update")
    op.execute(LINES_UPDATE)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS document_lines_frozen_update")
    op.execute(OLD_LINES_UPDATE)
    op.execute("DROP TRIGGER IF EXISTS documents_issued_guard")
    op.execute(OLD_GUARD)
    op.execute("DROP TRIGGER IF EXISTS settlements_authorized")
    for name in ("post_entry", "close_period"):
        body = routine_body(name)
        start = body.index("  IF NOT EXISTS (SELECT 1 FROM finance_seat s")
        end = body.index("END IF;", start) + len("END IF;\n")
        body = body[:start] + body[end:]
        op.execute(f"DROP PROCEDURE {name}")
        op.execute("CREATE " + body[body.index("PROCEDURE"):])
    op.execute("DROP PROCEDURE IF EXISTS touch_session")
    raise RuntimeError(
        "Restore 0008 recovery routines from migrations/versions/0002 and 0008 before removing Phase 7 columns; "
        "credential epochs and two-factor enrolments would otherwise be lost."
    )
