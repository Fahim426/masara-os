"""Frozen Phase 3 relational definitions created by revision 0005.

Do not edit after 0005 is applied. Later revisions add explicit operations and a
runtime module copies these definitions, as ``crm_v4`` does for ``crm_v3``.

Budgets and hours are planning figures. Nothing here posts revenue, expenses or
journal entries; the finance phases own those records.
"""

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import MEDIUMBLOB

meta = MetaData()
# Referenced tables from earlier revisions (id only, never created here).
for name in ("users", "parties", "leads", "meetings"):
    Table(name, meta, Column("id", Integer, primary_key=True))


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


def stamp(name, required=True):
    return Column(name, DateTime, nullable=not required)


def version():
    return Column("version", Integer, nullable=False, server_default="1")


def flag(name):
    return Column(name, Boolean, nullable=False, server_default="0")


projects = table(
    "projects",
    string("name", 180, True),
    fk("client_id", "parties", True),
    fk("lead_id", "leads"),
    fk("owner_id", "users", True),
    string("description", 2000),
    string("status", 20, True),
    string("priority", 12),
    Column("start_date", Date),
    Column("due_date", Date, index=True),
    Column("budget", Numeric(16, 2)),
    Column("estimated_hours", Numeric(8, 2)),
    flag("archived"),
    fk("created_by", "users", True),
    stamp("created_at"),
    stamp("updated_at"),
    stamp("completed_at", False),
    version(),
    CheckConstraint("budget IS NULL OR budget>=0", name="ck_projects_budget"),
    CheckConstraint(
        "estimated_hours IS NULL OR estimated_hours>=0", name="ck_projects_hours"
    ),
    CheckConstraint(
        "due_date IS NULL OR start_date IS NULL OR due_date>=start_date",
        name="ck_projects_dates",
    ),
)
members = table(
    "project_members",
    fk("project_id", "projects", True),
    fk("user_id", "users", True),
    string("role", 40),
    stamp("added_at"),
    UniqueConstraint("project_id", "user_id", name="uq_project_member"),
)
milestones = table(
    "milestones",
    fk("project_id", "projects", True),
    string("name", 180),
    Column("due", Date),
    flag("done"),
    stamp("completed_at", False),
    Column("position", Integer, nullable=False, server_default="0"),
    stamp("created_at"),
)
tasks = table(
    "tasks",
    fk("project_id", "projects", True),
    fk("milestone_id", "milestones"),
    fk("parent_id", "tasks"),
    string("title", 300),
    Column("description", Text),
    fk("assignee_id", "users"),
    string("status", 20, True),
    string("priority", 12),
    Column("due", Date, index=True),
    Column("estimate_hours", Numeric(8, 2)),
    Column("position", Integer, nullable=False, server_default="0"),
    flag("archived"),
    fk("created_by", "users", True),
    stamp("created_at"),
    stamp("updated_at"),
    stamp("completed_at", False),
    version(),
    CheckConstraint(
        "estimate_hours IS NULL OR estimate_hours>=0", name="ck_tasks_estimate"
    ),
)
comments = table(
    "task_comments",
    fk("task_id", "tasks", True),
    fk("author", "users", True),
    Column("body", Text, nullable=False),
    stamp("at"),
)
updates = table(
    "daily_updates",
    fk("user_id", "users", True),
    Column("day", Date, nullable=False, index=True),
    Column("completed", Text, nullable=False),
    Column("tomorrow", Text, nullable=False),
    Column("blockers", Text, nullable=False),
    stamp("created_at"),
    stamp("updated_at"),
    UniqueConstraint("user_id", "day", name="uq_daily_update"),
)
time_entries = table(
    "time_entries",
    fk("user_id", "users", True),
    fk("project_id", "projects", True),
    fk("task_id", "tasks"),
    Column("day", Date, nullable=False, index=True),
    Column("minutes", Integer, nullable=False),
    string("note", 500),
    stamp("created_at"),
    CheckConstraint("minutes BETWEEN 1 AND 1440", name="ck_time_minutes"),
)
project_events = table(
    "project_events",
    fk("project_id", "projects", True),
    fk("task_id", "tasks"),
    fk("actor", "users", True),
    string("kind", 40),
    string("summary", 2400),
    Column("changes", JSON),
    Column("at", DateTime, nullable=False, index=True),
)
project_files = table(
    "project_files",
    fk("project_id", "projects", True),
    fk("task_id", "tasks"),
    string("name"),
    Column("content", MEDIUMBLOB, nullable=False),
    fk("uploaded_by", "users", True),
    stamp("at"),
)
tables = [t for t in meta.sorted_tables if t.name not in ("users", "parties", "leads", "meetings")]
