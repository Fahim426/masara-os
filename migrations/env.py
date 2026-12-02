from alembic import context
from sqlalchemy import create_engine
from backend.config import db_url
from backend.schema import meta

with create_engine(db_url(migrate=True)).connect() as connection:
    context.configure(connection=connection, target_metadata=meta)
    with context.begin_transaction():
        context.run_migrations()
