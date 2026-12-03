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
