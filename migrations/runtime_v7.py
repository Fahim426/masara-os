"""Runtime view of all business tables after revision 0007 (adds billing)."""

from migrations import billing_v7
from migrations.runtime_v6 import *  # noqa: F401,F403  (re-export every Phase 1-4 table handle)
from migrations.runtime_v6 import meta

for t in billing_v7.tables:
    t.to_metadata(meta)

T = meta.tables
company_profile, documents, document_lines = T["company_profile"], T["documents"], T["document_lines"]
payments, payment_allocations, document_events = T["payments"], T["payment_allocations"], T["document_events"]
# Revision 0010 (statutory readiness).
from sqlalchemy import Column as _Column, Date as _Date, String as _String  # noqa: E402
company_profile.append_column(_Column("tax_policy_ref", _String(200), nullable=False, server_default=""))
company_profile.append_column(_Column("cutover_date", _Date))

# Phase 1-3 handles that runtime_v6 does not re-export. ``events`` stays the finance event table;
# the CRM activity table is ``crm_events``.
from migrations.runtime_v5 import (  # noqa: E402
    leads,
    enquiries,
    followups,
    contacts,
    meetings,
    members,
    milestones,
    tasks,
    updates,
    time_entries,
    project_events,
    comments,
)

crm_events = T["crm_events"]

# Revision 0011: stored report previews (exports render exactly what was previewed).
from sqlalchemy import JSON as _JSON, DateTime as _DateTime, Integer as _Integer, Table as _Table  # noqa: E402

report_snapshots = _Table(
    "report_snapshots", meta,
    _Column("id", _Integer, primary_key=True),
    _Column("token", _String(64), nullable=False, unique=True),
    _Column("kind", _String(40), nullable=False),
    _Column("params", _JSON, nullable=False),
    _Column("data", _JSON, nullable=False),
    _Column("digest", _String(64), nullable=False),
    _Column("created_by", _Integer, nullable=False),
    _Column("created_at", _DateTime, nullable=False),
)
