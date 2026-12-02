"""Phase 3: projects, milestones, tasks, daily updates, time and project files.

Additive only. Creates new tables and one nullable column linking existing CRM
meetings to a project, so internal meetings reuse the CRM meeting record.
"""

from alembic import op
import sqlalchemy as sa
from migrations.projects_v5 import meta, tables

revision = "0005"
down_revision = "0004"


def upgrade():
    meta.create_all(op.get_bind(), tables=tables)
    op.add_column("meetings", sa.Column("project_id", sa.Integer, nullable=True))
    op.create_index("ix_meetings_project_id", "meetings", ["project_id"])
    op.create_foreign_key(
        "fk_meetings_project", "meetings", "projects", ["project_id"], ["id"]
    )


def downgrade():
    raise RuntimeError(
        "Project data requires an explicit archival migration before removal."
    )
