"""Founder titles, initial-password tracking and a compare-and-set password change.

Additive. ``users.title`` is the display designation (for example "Co-founder & CEO").
``users.password_initial`` marks accounts that still use the shared initial password; a
production preflight refuses to pass while any active account has it. ``change_password``
lets the runtime account change one password only when the caller proves the current hash,
and revokes that user's other sessions.
"""

from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"


def upgrade():
    op.add_column("users", sa.Column("title", sa.String(60), nullable=False, server_default=""))
    op.add_column("users", sa.Column("password_initial", sa.Boolean, nullable=False, server_default=sa.false()))
    op.execute("""CREATE PROCEDURE change_password(IN target INT, IN current_hash VARCHAR(255), IN replacement_hash VARCHAR(255), IN keep_session CHAR(64))
    SQL SECURITY DEFINER
    BEGIN
      DECLARE changed INT DEFAULT 0;
      UPDATE users SET password_hash=replacement_hash, password_initial=0
        WHERE id=target AND active=1 AND password_hash=current_hash;
      SET changed = ROW_COUNT();
      IF changed = 1 THEN
        DELETE FROM sessions WHERE user_id=target AND digest<>keep_session;
        INSERT INTO audit_events(actor,action,time) VALUES(target,'password.changed',UNIX_TIMESTAMP());
      END IF;
      SELECT changed AS changed;
    END""")


def downgrade():
    op.execute("DROP PROCEDURE change_password")
    op.drop_column("users", "password_initial")
    op.drop_column("users", "title")
