"""Phase 2 completion: runtime view of CRM tables after revision 0004.

Revision 0003 created tables from the frozen ``crm_v3`` snapshot. Revision 0004
adds columns and indexes with explicit operations. This module copies the v3
definitions and appends the 0004 columns so runtime queries see the current
shape without changing the frozen snapshot.
"""

from sqlalchemy import Column, DateTime, Index, MetaData, String
from migrations import crm_v3 as v3

meta = MetaData()
v3.meta.tables["users"].to_metadata(meta)


def copy(table):
    return table.to_metadata(meta)


leads = copy(v3.leads)
clients = copy(v3.clients)
contacts = copy(v3.contacts)
enquiries = copy(v3.enquiries)
meetings = copy(v3.meetings)
followups = copy(v3.followups)
events = copy(v3.events)
files = copy(v3.files)
commands = copy(v3.commands)
lock = copy(v3.lock)

ADDED = {
    "leads": [
        Column("stage_changed_at", DateTime),
        Column("won_at", DateTime),
        Column("lost_at", DateTime),
    ],
    "parties": [
        Column("website", String(255), nullable=False, server_default=""),
        Column("country", String(100), nullable=False, server_default=""),
    ],
    "contacts": [Column("title", String(120), nullable=False, server_default="")],
}
for name, columns in ADDED.items():
    for column in columns:
        meta.tables[name].append_column(column)

INDEXES = [
    ("ix_leads_owner_stage", "leads", ["owner_id", "stage"]),
    ("ix_leads_created", "leads", ["created_at"]),
    ("ix_followups_owner_done_due", "followups", ["owner_id", "done", "due"]),
    ("ix_crm_events_at", "crm_events", ["at"]),
    ("ix_parties_email", "parties", ["email"]),
    ("ix_parties_phone", "parties", ["phone"]),
]
for name, table, cols in INDEXES:
    Index(name, *[meta.tables[table].c[c] for c in cols])
