"""Allow a short-lived recovery token to change only its owner's password."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    op.create_table(
        "identity_tokens",
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.id"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("digest", sa.String(64), unique=True, nullable=False),
        sa.Column("expires", sa.Integer, nullable=False),
        mysql_engine="InnoDB",
    )
    op.execute("""CREATE PROCEDURE redeem_reset(IN token_digest CHAR(64), IN replacement_hash VARCHAR(255))
    SQL SECURITY DEFINER
    BEGIN
      DECLARE target INT DEFAULT NULL;
      SELECT user_id INTO target FROM identity_tokens WHERE digest=token_digest
        AND expires>UNIX_TIMESTAMP() FOR UPDATE;
      IF target IS NOT NULL THEN
        UPDATE users SET password_hash=replacement_hash WHERE id=target AND active=1;
        DELETE FROM sessions WHERE user_id=target;
        DELETE FROM identity_tokens WHERE user_id=target;
        INSERT INTO audit_events(actor,action,time) VALUES(target,'password.reset',UNIX_TIMESTAMP());
      END IF;
      SELECT target IS NOT NULL AS accepted;
    END""")


def downgrade():
    op.execute("DROP PROCEDURE redeem_reset")
    op.drop_table("identity_tokens")
