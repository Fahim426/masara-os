"""Runtime view of CRM and project tables after revision 0005.

Copies the CRM tables (``crm_v4``) and the frozen project tables (``projects_v5``)
into one MetaData and appends ``meetings.project_id``, so queries can join across
both modules without editing either frozen snapshot.
"""

from sqlalchemy import Column, ForeignKey, Integer, MetaData, String
from migrations import crm_v4, projects_v5

meta = MetaData()
for t in crm_v4.meta.sorted_tables:
    t.to_metadata(meta)
for t in projects_v5.tables:
    t.to_metadata(meta)

T = meta.tables
leads, clients, contacts = T["leads"], T["parties"], T["contacts"]
enquiries, meetings, followups = T["enquiries"], T["meetings"], T["followups"]
events, files, commands, lock = T["crm_events"], T["crm_files"], T["crm_commands"], T["crm_lock"]
meetings.append_column(Column("project_id", Integer, ForeignKey("projects.id"), index=True))

projects, members, milestones = T["projects"], T["project_members"], T["milestones"]
tasks, comments, updates = T["tasks"], T["task_comments"], T["daily_updates"]
time_entries, project_events, project_files = (
    T["time_entries"],
    T["project_events"],
    T["project_files"],
)

# Revision 0009: SHA-256 of each stored attachment, verified on download.
files.append_column(Column("sha256", String(64)))
project_files.append_column(Column("sha256", String(64)))
