from sqlalchemy import (
    MetaData,
    Table,
    Column as C,
    Integer as I,
    String as S,
    Boolean,
    BigInteger,
    DateTime,
    JSON,
    LargeBinary,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
)

meta = MetaData()


def table(name, *columns):
    return Table(name, meta, *columns, mysql_engine="InnoDB", mysql_charset="utf8mb4")


users = table(
    "users",
    C("id", I, primary_key=True),
    C("email", S(180), nullable=False, unique=True),
    C("name", S(80), nullable=False),
    C("password_hash", S(255), nullable=False),
    C("founder", Boolean, nullable=False),
    C("admin", Boolean, nullable=False),
    C("active", Boolean, nullable=False),
    C("title", S(60), nullable=False, server_default=""),
    C("password_initial", Boolean, nullable=False, server_default="0"),
    # Revision 0009: two-factor state, credential epoch and activation.
    C("mfa_secret", LargeBinary(128)),
    C("mfa_pending", LargeBinary(128)),
    C("mfa_enabled", Boolean, nullable=False, server_default="0"),
    C("mfa_last_step", BigInteger, nullable=False, server_default="0"),
    C("mfa_recovery", JSON),
    C("credential_epoch", I, nullable=False, server_default="0"),
    C("activated_at", DateTime),
)
seat = table(
    "finance_seat",
    C("id", I, primary_key=True, autoincrement=False),
    C("holder", ForeignKey("users.id"), nullable=False, unique=True),
    CheckConstraint("id = 1"),
)
sessions = table(
    "sessions",
    C("digest", S(64), primary_key=True),
    C("user_id", ForeignKey("users.id"), nullable=False),
    C("csrf", S(64), nullable=False),
    C("created", I, nullable=False),
    C("seen", I, nullable=False),
    C("stage", S(8), nullable=False, server_default="full"),
    C("verified_at", I, nullable=False, server_default="0"),
)
audit = table(
    "audit_events",
    C("id", I, primary_key=True),
    C("actor", ForeignKey("users.id")),
    C("action", S(48), nullable=False),
    C("time", I, nullable=False),
    C("target", S(64), nullable=False, server_default=""),
    C("detail", S(255), nullable=False, server_default=""),
)
limits = table(
    "login_buckets",
    C("bucket", S(64), primary_key=True),
    C("window", I, primary_key=True),
    C("attempts", I, nullable=False),
)
demo = table(
    "demo_metrics",
    C("id", I, primary_key=True),
    C("month", I, nullable=False),
    C("metric", S(24), nullable=False),
    C("units", I, nullable=False),
    UniqueConstraint("month", "metric"),
    CheckConstraint("units >= 0"),
)
identity_tokens = table(
    "identity_tokens",
    C("user_id", ForeignKey("users.id"), primary_key=True, autoincrement=False),
    C("digest", S(64), unique=True, nullable=False),
    C("expires", I, nullable=False),
    C("purpose", S(12), nullable=False, server_default="reset"),
    C("epoch", I, nullable=False, server_default="0"),
)
