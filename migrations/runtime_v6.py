"""Runtime view of all business tables after revision 0006.

Extends ``runtime_v5`` (CRM and projects) with the frozen finance tables so
queries can join finance records to clients, projects and users.
"""

from sqlalchemy import Column, Integer, Table
from migrations import finance_v6
from migrations.runtime_v5 import meta

for t in finance_v6.tables:
    t.to_metadata(meta)
if "users" not in meta.tables:
    Table("users", meta, Column("id", Integer, primary_key=True))

T = meta.tables
finance_lock, number_series = T["finance_lock"], T["number_series"]
accounts, periods, counterparties = T["accounts"], T["periods"], T["counterparties"]
categories, subscriptions, renewal_reminders = (
    T["expense_categories"],
    T["subscriptions"],
    T["renewal_reminders"],
)
expense_requests, request_events = T["expense_requests"], T["request_events"]
events, posting_lines, entries, lines = (
    T["finance_events"],
    T["posting_lines"],
    T["journal_entries"],
    T["journal_lines"],
)
settlements, prepaid = T["settlements"], T["prepaid_schedules"]
statements, bank_lines, matches, match_members = (
    T["bank_statements"],
    T["bank_lines"],
    T["recon_matches"],
    T["recon_members"],
)
finance_files = T["finance_files"]
clients, projects, users_table = T["parties"], T["projects"], T["users"]

# Revision 0011: external bank reference for cross-route duplicate detection.
from sqlalchemy import String as _String  # noqa: E402

events.append_column(Column("bank_reference", _String(80), nullable=True))
