"""Custodian-only local equivalent of delivering a reset link to its verified owner."""

import argparse
import secrets
from sqlalchemy import create_engine, select, text
from .config import db_url, LOCAL, ENV
from .schema import users
from .security import digest, now, record


def issue(email):
    token = secrets.token_urlsafe(32)
    with create_engine(db_url(True)).begin() as db:
        uid = db.scalar(
            select(users.c.id).where(users.c.email == email, users.c.active == True)
        )
        if uid is None:
            raise ValueError("Unknown local account")
        db.execute(
            text(
                "INSERT INTO identity_tokens(user_id,digest,expires) VALUES(:id,:d,:e) ON DUPLICATE KEY UPDATE digest=:d,expires=:e"
            ),
            dict(id=uid, d=digest(token), e=now() + 1200),
        )
        record(db, "recovery.issued", uid)
    return token


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "email",
        choices=[name + "@masara.test" for name in ("nora", "amir", "leila", "omar")],
    )
    email = parser.parse_args().email
    path = LOCAL / "private" / (ENV + "-reset-" + email.split("@")[0] + ".txt")
    path.write_text(issue(email))
    print(f"Private 20-minute recovery handoff written to {path}")
