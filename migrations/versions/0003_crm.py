from alembic import op
from migrations.crm_v3 import meta, tables, lock

revision = "0003"
down_revision = "0002"


def upgrade():
    db = op.get_bind()
    meta.create_all(db, tables=tables)
    if not db.execute(lock.select()).first():
        db.execute(lock.insert().values(id=1))


def downgrade():
    raise RuntimeError(
        "CRM data requires an explicit archival migration before removal."
    )
