"""Mark the CRM as initialized once per local schema.

A fresh installation starts empty: no sample opportunities, contacts or events are created.
"""

from sqlalchemy import create_engine, select
from .config import db_url
from migrations.crm_v3 import lock


def seed():
    with create_engine(db_url(True)).begin() as db:
        if db.scalar(select(lock.c.initialized).where(lock.c.id == 1).with_for_update()):
            return
        db.execute(lock.update().where(lock.c.id == 1).values(initialized=1))


if __name__ == "__main__":
    seed()
