"""Initial schema. The versioned metadata is an immutable migration snapshot."""

from alembic import op
from migrations.schema_v1 import meta

revision = "0001"
down_revision = None


def upgrade():
    meta.create_all(op.get_bind(), checkfirst=True)


def downgrade():
    meta.drop_all(op.get_bind(), checkfirst=False)
