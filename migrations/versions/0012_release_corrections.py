"""Current finance authority, release readiness and official document provenance. No ledger rewrites."""
from importlib import import_module
import os

from alembic import op
import sqlalchemy as sa
from migrations.release_0012 import ADVANCE_EXCEPTIONS, BANK_GAPS, OPENING_STATE, READINESS

revision = "0012"
down_revision = "0011"
previous = import_module("migrations.versions.0011_rule_integrity")


def replace_guard(routine, actor, new, reverse=False):
    before = previous.BOUND.format(actor=actor, message=previous.POST_MSG)
    old, replacement = (new, before) if reverse else (before, new)
    if old in previous.routine_body(routine):
        previous.replace_routine(routine, old, replacement)
    elif replacement not in previous.routine_body(routine):
        raise RuntimeError(f"Unexpected {routine} definition")


def production():
    return "TRUE" if os.environ.get("MASARA_ENV") == "production" else "SUBSTRING_INDEX(USER(),'@',1)='runtime_production'"


def post_guard():
    return f"""  BEGIN
    DECLARE event_kind VARCHAR(24);
    DECLARE event_treatment VARCHAR(24);
    SELECT kind,treatment INTO event_kind,event_treatment FROM finance_events WHERE id=p_event FOR SHARE;
    CALL assert_actor(v_actor, TRUE, event_kind IN ('opening','reversal') OR (event_kind='journal' AND event_treatment<>'credit_note'));
    IF {production()} THEN CALL assert_books_ready(IF(event_kind='reversal' AND event_treatment='opening','opening_reversal',event_kind),v_date); END IF;
  END;"""


CLOSE = """  BEGIN
    DECLARE first_day, last_day DATE;
    CALL assert_actor(p_actor, TRUE, TRUE);
    IF @@transaction_isolation <> 'READ-COMMITTED' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Period close requires a current read transaction'; END IF;
    SELECT start_date,end_date INTO first_day,last_day FROM periods WHERE id=p_period FOR UPDATE;
    IF last_day >= DATE(UTC_TIMESTAMP() + INTERVAL 4 HOUR) OR EXISTS (
""" + BANK_GAPS.replace(":start", "first_day").replace(":end", "last_day") + """
    ) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Period needs completed bank statement coverage'; END IF;
  END;"""


def trigger(name, operation, table, body):
    op.execute(f"DROP TRIGGER IF EXISTS {name}")
    op.execute(f"CREATE TRIGGER {name} BEFORE {operation} ON {table} FOR EACH ROW BEGIN {body} END")


ISSUE = """
    IF NEW.number IS NULL OR NEW.issue_date IS NULL OR NEW.issued_by IS NULL OR NEW.issued_at IS NULL
       OR NEW.snapshot IS NULL OR JSON_TYPE(NEW.snapshot)<>'OBJECT' OR NEW.snapshot_hash IS NULL
       OR NEW.snapshot_hash NOT REGEXP '^[a-f0-9]{64}$' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Official document requires a numbered, attributed snapshot';
    END IF;
    IF @masara_snapshot IS NULL OR NOT (NEW.snapshot <=> CAST(@masara_snapshot AS JSON))
       OR NOT (NEW.snapshot_hash <=> SHA2(@masara_snapshot,256))
       OR NOT (JSON_UNQUOTE(JSON_EXTRACT(NEW.snapshot,'$.kind')) <=> NEW.kind)
       OR NOT (JSON_UNQUOTE(JSON_EXTRACT(NEW.snapshot,'$.number')) <=> NEW.number) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Issued snapshot content or digest differs'; END IF;
    CALL assert_actor(NEW.issued_by, TRUE, FALSE);
    IF NEW.kind IN ('invoice','credit_note') AND NOT EXISTS (
        SELECT 1 FROM finance_events e JOIN journal_entries j ON j.event_id=e.id
        WHERE e.id=NEW.event_id AND e.source_type=NEW.kind AND e.source_id=NEW.id
        AND j.posted_by=NEW.issued_by AND j.effective_date=NEW.issue_date
        AND e.reference=NEW.number AND e.counterparty_id=NEW.counterparty_id
        AND e.project_id <=> NEW.project_id
        AND ((NEW.kind='invoice' AND e.kind='income' AND j.total=NEW.total-NEW.prior_billed)
          OR (NEW.kind='credit_note' AND e.kind='journal' AND e.treatment='credit_note' AND j.total=NEW.total))
        FOR SHARE) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Document requires its own posted journal'; END IF;
    IF NEW.kind='receipt' AND NOT EXISTS (
        SELECT 1 FROM payments p JOIN finance_events e ON e.id=p.event_id JOIN journal_entries j ON j.event_id=e.id
        WHERE p.id=NEW.payment_id AND p.number=NEW.number AND e.kind='receipt' AND p.created_by=NEW.issued_by
        AND j.posted_by=NEW.issued_by AND p.counterparty_id=NEW.counterparty_id AND p.client_id <=> NEW.client_id
        AND e.counterparty_id=p.counterparty_id AND e.cash_account_id=p.cash_account_id
        AND p.amount=NEW.total AND j.total=p.amount AND p.effective_date=NEW.issue_date AND j.effective_date=NEW.issue_date
        FOR SHARE) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Receipt requires its own posted payment'; END IF;
"""


def upgrade():
    op.execute("""CREATE TABLE IF NOT EXISTS opening_reviews (
        id INT PRIMARY KEY AUTO_INCREMENT, profile_version INT NOT NULL, last_change INT NOT NULL,
        zero_opening BOOLEAN NOT NULL, tax_treatment ENUM('no_vat_charged') NOT NULL, evidence VARCHAR(200) NOT NULL, actor INT NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(actor) REFERENCES users(id),
        CHECK (CHAR_LENGTH(TRIM(evidence))>0)
    ) ENGINE=InnoDB""")
    op.execute("""CREATE TABLE IF NOT EXISTS advance_history_issues (
        debit_line INT PRIMARY KEY, short_at_posting DECIMAL(18,2) NOT NULL, differing_actor BOOLEAN NOT NULL,
        FOREIGN KEY(debit_line) REFERENCES journal_lines(id)
    ) ENGINE=InnoDB""")
    # Preserve the 0011 allocations as evidence. Compare at the debit's effective date and
    # against its journal author. A later funding date must never certify an earlier debit.
    op.execute("INSERT IGNORE INTO advance_history_issues " + ADVANCE_EXCEPTIONS)
    count = op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM advance_history_issues"))
    if count:
        print(f"Historical advance exceptions requiring review: {count}. Production posting is blocked.")
    for name in ("assert_draft_editor", "assert_actor", "assert_books_ready"):
        op.execute(f"DROP PROCEDURE IF EXISTS {name}")
    op.execute(f"""CREATE PROCEDURE assert_actor(IN actor_id INT, IN seat_required BOOLEAN, IN fresh BOOLEAN)
        SQL SECURITY DEFINER BEGIN
        DECLARE locked_id, verified_id INT DEFAULT NULL;
        IF seat_required THEN SELECT id INTO locked_id FROM finance_lock WHERE id=1 FOR UPDATE; END IF;
        SELECT u.id INTO verified_id FROM sessions ss JOIN users u ON u.id=ss.user_id
          JOIN finance_seat fs ON fs.id=1 WHERE ss.digest=SHA2(@masara_session,256)
          AND (actor_id IS NULL OR actor_id=u.id) AND (NOT seat_required OR fs.holder=u.id)
          AND u.active=1 AND u.founder=1 AND u.password_initial=0 AND ss.stage='full'
          AND ss.seen>UNIX_TIMESTAMP()-1800 AND ss.created>UNIX_TIMESTAMP()-43200
          AND (NOT fresh OR ss.verified_at>=UNIX_TIMESTAMP()-900)
          AND (NOT seat_required OR NOT ({production()}) OR u.mfa_enabled=1) FOR SHARE;
        IF verified_id IS NULL THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='A current signed-in finance founder session is required'; END IF;
        END""")
    op.execute("""CREATE PROCEDURE assert_draft_editor(IN kind_ VARCHAR(12), IN author INT)
        SQL SECURITY DEFINER BEGIN
        IF kind_='quotation' AND EXISTS (SELECT 1 FROM sessions WHERE user_id=author
            AND digest=SHA2(@masara_session,256) FOR SHARE) THEN CALL assert_actor(author,FALSE,FALSE);
        ELSE CALL assert_actor(NULL,TRUE,FALSE); END IF;
        END""")
    op.execute(f"""CREATE PROCEDURE assert_books_ready(IN event_kind VARCHAR(24), IN day_ DATE)
        SQL SECURITY DEFINER BEGIN
        IF @@transaction_isolation <> 'READ-COMMITTED' THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Production posting requires a current read transaction';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM ({READINESS}) r WHERE r.roster_ok AND r.identities_ok
            AND r.statutory_ok AND r.advances_ok AND (event_kind='opening_reversal' OR IF(event_kind='opening', day_<=r.cutover_date,
            r.openings_ok AND day_>=r.cutover_date))) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Production books are not ready for this posting';
        END IF; END""")
    op.execute("DROP PROCEDURE IF EXISTS touch_session")
    op.execute("""CREATE PROCEDURE touch_session(IN p_digest CHAR(64)) SQL SECURITY DEFINER BEGIN
        UPDATE sessions SET seen=UNIX_TIMESTAMP() WHERE digest=p_digest AND stage='full'
        AND seen>UNIX_TIMESTAMP()-1800 AND created>UNIX_TIMESTAMP()-43200; END""")
    replace_guard("post_entry", "v_actor", post_guard())
    replace_guard("close_period", "p_actor", CLOSE)
    trigger("settlements_authorized", "INSERT", "settlements", """
        CALL assert_actor(NEW.actor,TRUE,NEW.reverses IS NOT NULL);
        IF NEW.amount<=0 OR NOT EXISTS (SELECT 1 FROM periods p WHERE NEW.effective_date BETWEEN
            p.start_date AND p.end_date AND p.status='open' FOR SHARE) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Allocations need a positive amount and an open financial period'; END IF;
    """)
    trigger("opening_reviews_authorized", "INSERT", "opening_reviews", f"""
        CALL assert_actor(NEW.actor, TRUE, TRUE);
        IF NOT EXISTS (SELECT 1 FROM company_profile p CROSS JOIN ({OPENING_STATE}) o
            WHERE p.id=1 AND p.version=NEW.profile_version AND o.last_change=NEW.last_change AND o.late=0
            AND NEW.zero_opening=(o.live=0)) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Opening review does not match the current books'; END IF;
    """)
    trigger("company_profile_authorized", "UPDATE", "company_profile", """
        IF SUBSTRING_INDEX(USER(),'@',1) LIKE 'runtime!_%' ESCAPE '!' THEN
            CALL assert_actor(NEW.updated_by,TRUE,TRUE);
            IF NEW.updated_by IS NULL OR NEW.version<>OLD.version+1 THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='An attributed profile revision is required'; END IF;
        END IF;
    """)
    for operation, parent in (("insert", "NEW"), ("delete", "OLD"), ("update", "OLD")):
        trigger("document_lines_frozen_" + operation, operation.upper(), "document_lines", f"""
            DECLARE parent_kind, parent_status VARCHAR(12);
            DECLARE author INT;
            SELECT kind,status,created_by INTO parent_kind,parent_status,author FROM documents
                WHERE id={parent}.document_id FOR SHARE;
            IF parent_status<>'draft' THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Lines of an issued document are immutable'; END IF;
            CALL assert_draft_editor(parent_kind,author);
            {("IF NEW.document_id<>OLD.document_id THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='A line belongs to its original draft'; END IF;" if operation == "update" else "")}
        """)
    trigger("documents_creation_guard", "INSERT", "documents", """
        IF NEW.status='draft' AND NEW.kind IN ('quotation','invoice','credit_note') THEN
            CALL assert_actor(NEW.created_by,NEW.kind<>'quotation',FALSE);
            IF NEW.created_by IS NULL OR NEW.event_id IS NOT NULL OR NEW.pdf_sha256 IS NOT NULL
               OR NEW.payment_id IS NOT NULL OR (NEW.kind<>'credit_note' AND NEW.number IS NOT NULL) THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Invalid draft provenance'; END IF;
        ELSEIF NEW.kind='receipt' AND NEW.status='issued' AND NEW.created_by=NEW.issued_by THEN
    """ + ISSUE + """
        ELSE SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Create a draft before issuing this document'; END IF;
    """)
    trigger("documents_transition_guard", "UPDATE", "documents", """
        IF NOT(OLD.pdf_sha256 <=> NEW.pdf_sha256) THEN
            IF OLD.status='draft' OR NEW.pdf_sha256 NOT REGEXP '^[a-f0-9]{64}$' THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Invalid PDF publication'; END IF;
            CALL assert_actor(NULL,FALSE,FALSE);
        END IF;
        IF OLD.status='draft' AND NEW.status<>'issued' THEN
            CALL assert_draft_editor(OLD.kind,OLD.created_by);
            IF NEW.event_id IS NOT NULL OR NEW.payment_id IS NOT NULL OR NEW.number IS NOT NULL THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='A draft cannot claim an issued document reference'; END IF;
        END IF;
        IF OLD.kind<>NEW.kind OR NOT(OLD.created_by <=> NEW.created_by) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Document origin is immutable'; END IF;
        IF OLD.status='draft' AND NEW.status='issued' THEN
    """ + ISSUE + """
        ELSEIF OLD.status<>'draft' AND OLD.status<>NEW.status THEN
            CALL assert_actor(IF(NEW.status='accepted',NEW.accepted_user,NULL),TRUE,NEW.status='void');
            IF NEW.status='accepted' AND NEW.accepted_user IS NULL THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Acceptance needs an actor'; END IF;
        END IF;
        IF OLD.status<>'draft' AND NOT(NEW.client_id <=> OLD.client_id) THEN
            CALL assert_actor(NULL,TRUE,FALSE); END IF;
        IF OLD.status<>'draft' AND (NOT(NEW.event_id <=> OLD.event_id) OR NOT(NEW.counterparty_id <=> OLD.counterparty_id)
           OR (NOT(NEW.client_id <=> OLD.client_id) AND NOT(OLD.kind='quotation' AND OLD.client_id IS NULL
               AND EXISTS (SELECT 1 FROM leads l WHERE l.id=OLD.lead_id AND l.client_id=NEW.client_id FOR SHARE)))
           OR (NOT(NEW.project_id <=> OLD.project_id)
              AND NOT(OLD.kind='quotation' AND OLD.status='issued' AND NEW.status='accepted'))) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Issued source links are immutable'; END IF;
    """)


def downgrade():
    for name in ("documents_transition_guard","documents_creation_guard","company_profile_authorized","opening_reviews_authorized","settlements_authorized"):
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    op.execute(previous.SETTLEMENT_GUARD)
    for operation, parent in (("insert", "NEW"), ("delete", "OLD"), ("update", "OLD")):
        other = " OR (SELECT status FROM documents WHERE id=NEW.document_id)<>'draft'" if operation == "update" else ""
        trigger("document_lines_frozen_" + operation, operation.upper(), "document_lines", f"""
            IF (SELECT status FROM documents WHERE id={parent}.document_id)<>'draft'{other} THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Lines of an issued document are immutable'; END IF;
        """)
    replace_guard("close_period", "p_actor", CLOSE, reverse=True)
    replace_guard("post_entry", "v_actor", post_guard(), reverse=True)
    op.execute("DROP PROCEDURE touch_session")
    op.execute(import_module("migrations.versions.0009_phase7_security").TOUCH)
    op.execute("DROP PROCEDURE assert_books_ready")
    op.execute("DROP PROCEDURE assert_draft_editor")
    op.execute("DROP PROCEDURE assert_actor")
    op.drop_table("advance_history_issues")
    op.drop_table("opening_reviews")
