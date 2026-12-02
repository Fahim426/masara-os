"""Complete Phase 2 CRM: stage timestamps, client profile fields and indexes.

Additive only. Existing records are preserved and timestamps are backfilled
from the append-only CRM event history where it exists.
"""

from alembic import op
import sqlalchemy as sa
from migrations.crm_v4 import ADDED, INDEXES

revision = "0004"
down_revision = "0003"


def upgrade():
    for table, columns in ADDED.items():
        for column in columns:
            default = column.server_default
            op.add_column(
                table,
                sa.Column(
                    column.name,
                    column.type,
                    nullable=column.nullable,
                    server_default=default.arg if default is not None else None,
                ),
            )
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols)
    op.execute(
        """UPDATE leads l SET stage_changed_at = COALESCE(
            (SELECT MAX(e.at) FROM crm_events e WHERE e.lead_id = l.id
              AND e.kind IN ('stage.changed', 'lead.converted')),
            l.created_at)"""
    )
    op.execute(
        """UPDATE leads l SET won_at = COALESCE(
            (SELECT MIN(e.at) FROM crm_events e WHERE e.lead_id = l.id
              AND e.kind = 'lead.converted'), l.updated_at)
           WHERE l.stage = 'Won'"""
    )
    op.execute(
        """UPDATE leads l SET lost_at = COALESCE(
            (SELECT MAX(e.at) FROM crm_events e WHERE e.lead_id = l.id
              AND e.kind = 'stage.changed' AND RIGHT(e.summary, 5) = ' Lost'),
            l.updated_at)
           WHERE l.stage = 'Lost'"""
    )
    op.alter_column(
        "leads", "stage_changed_at", existing_type=sa.DateTime, nullable=False
    )


def downgrade():
    raise RuntimeError(
        "CRM data requires an explicit archival migration before removal."
    )
