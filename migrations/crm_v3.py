"""Frozen Phase 2 relational definitions shared by the initial CRM migration."""

from sqlalchemy import (
    MetaData,
    Table,
    Column,
    Integer,
    String,
    Text,
    Date,
    DateTime,
    Numeric,
    Boolean,
    ForeignKey,
    CheckConstraint,
    JSON,
)
from sqlalchemy.dialects.mysql import MEDIUMBLOB

meta = MetaData()
Table("users", meta, Column("id", Integer, primary_key=True))


def table(name, *cols):
    return Table(
        name,
        meta,
        Column("id", Integer, primary_key=True),
        *cols,
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )


def fk(name, target, required=False):
    return Column(
        name, Integer, ForeignKey(target + ".id"), nullable=not required, index=True
    )


def string(name, length=180, index=False):
    return Column(name, String(length), nullable=False, server_default="", index=index)


def stamp(name):
    return Column(name, DateTime, nullable=False)


def parents():
    return [fk("lead_id", "leads"), fk("client_id", "parties")]


def owner():
    return fk("owner_id", "users", True)


def version():
    return Column("version", Integer, nullable=False, server_default="1")


lock = table(
    "crm_lock", Column("initialized", Integer, nullable=False, server_default="0")
)
clients = table(
    "parties",
    string("name", 180, True),
    string("kind", 20),
    string("status", 20),
    string("address", 500),
    string("billing", 500),
    string("email"),
    string("phone", 40),
    string("notes", 2000),
    version(),
)
contacts = table(
    "contacts",
    fk("client_id", "parties", True),
    string("name"),
    string("email"),
    string("phone", 40),
    Column("primary", Boolean, nullable=False),
)
leads = table(
    "leads",
    string("name", 180, True),
    string("contact"),
    string("email", 180, True),
    string("phone", 40, True),
    string("website", 255),
    string("country", 100),
    string("location"),
    string("source", 100, True),
    string("requirement", 2000),
    Column("value", Numeric(16, 2)),
    owner(),
    fk("initial_owner_id", "users", True),
    string("priority", 12, True),
    Column("expected_close", Date),
    string("stage", 20, True),
    string("lost_reason", 500),
    string("notes", 2000),
    Column("archived", Boolean, nullable=False, server_default="0"),
    fk("client_id", "parties"),
    string("name_key", 180, True),
    string("domain_key", 255, True),
    stamp("created_at"),
    stamp("updated_at"),
    version(),
    CheckConstraint("value IS NULL OR value>=0"),
)
enquiries = table(
    "enquiries",
    *parents(),
    string("source", 100),
    string("requirement", 2000),
    Column("budget", Numeric(16, 2)),
    owner(),
    string("priority", 12),
    string("status", 30),
    Column("followup_date", Date),
    string("notes", 2000),
    stamp("created_at"),
)
meetings = table(
    "meetings",
    *parents(),
    stamp("at"),
    string("participants", 500),
    string("summary", 2000),
    string("decisions", 2000),
    string("actions", 2000),
    owner(),
    Column("deadline", Date),
)
followups = table(
    "followups",
    *parents(),
    fk("meeting_id", "meetings"),
    fk("enquiry_id", "enquiries"),
    string("subject", 500),
    Column("due", Date, nullable=False, index=True),
    owner(),
    Column("done", Boolean, nullable=False, server_default="0"),
    Column("completed_at", DateTime),
)
events = table(
    "crm_events",
    *parents(),
    fk("enquiry_id", "enquiries"),
    fk("actor", "users", True),
    string("kind", 40),
    string("summary", 2400),
    Column("changes", JSON),
    stamp("at"),
)
files = table(
    "crm_files",
    *parents(),
    fk("enquiry_id", "enquiries"),
    string("name"),
    Column("content", MEDIUMBLOB, nullable=False),
)
commands = table(
    "crm_commands",
    Column("request_key", String(36), unique=True, nullable=False),
    fk("actor", "users", True),
    string("fingerprint", 64),
    Column("result", JSON, nullable=False),
)
tables = [t for t in meta.sorted_tables if t.name != "users"]
