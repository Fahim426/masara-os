"""Local fixtures and founder onboarding. Never change passwords on a repeated run.

Development: the four Masara founders (see FOUNDERS). They share one initial password held in
``.local/private/founder-initial-password.txt`` (generated if absent, never committed) and each
must change it in Settings before production; ``scripts/preflight.py`` enforces that.
Test: synthetic accounts, kept only in the isolated test schema.
"""

import json
import secrets
import time
from sqlalchemy import bindparam, create_engine, delete, select, text, update
from .config import db_url, ENV, LOCAL
from .schema import users, seat, sessions, audit
from .security import hasher

PRIVATE = LOCAL / "private"
PASSWORD_FILE = PRIVATE / "founder-initial-password.txt"
# (email, name, title). Only the first holds the finance seat; nobody is a technical administrator.
FOUNDERS = [
    ("shahin@masaraai.com", "Shahin", "Co-founder"),
    ("fahim@masaraai.com", "Fahim", "Co-founder"),
    ("abner@masaraai.com", "Abner", "Co-founder"),
    ("hafiz@masaraai.com", "Hafiz", "Co-founder & CEO"),
]


def initial_password():
    if not PASSWORD_FILE.exists():
        PASSWORD_FILE.write_text(secrets.token_urlsafe(18))
    return PASSWORD_FILE.read_text().strip()


def onboard(db, password):
    """Idempotently make exactly the four founders the only active accounts.

    Existing accounts are never deleted: other users are retired (inactive, sessions and recovery
    tokens revoked) so assignments, history and audit records keep their references.
    """
    emails = [e for e, _, _ in FOUNDERS]
    ids = {}
    for email, name, title in FOUNDERS:
        row = db.execute(select(users.c.id).where(users.c.email == email)).first()
        if row:
            ids[email] = row[0]
            db.execute(update(users).where(users.c.id == row[0]).values(name=name, title=title, founder=True, admin=False, active=True))
        else:
            ids[email] = db.execute(
                users.insert().values(
                    email=email, name=name, title=title, password_hash=hasher.hash(password),
                    founder=True, admin=False, active=True, password_initial=True,
                )
            ).inserted_primary_key[0]
    others = [r[0] for r in db.execute(select(users.c.id).where(users.c.email.not_in(emails)))]
    if others:
        db.execute(update(users).where(users.c.id.in_(others)).values(active=False, admin=False))
        db.execute(delete(sessions).where(sessions.c.user_id.in_(others)))
        db.execute(text("DELETE FROM identity_tokens WHERE user_id IN :ids").bindparams(bindparam("ids", others, expanding=True)))
    holder = ids[FOUNDERS[0][0]]
    # Succession takes the posting lock first (same order as every financial command), and the
    # outgoing holder's sessions are revoked so no in-flight browser keeps seat authority.
    if db.execute(text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='finance_lock'")).scalar():
        db.execute(text("SELECT id FROM finance_lock WHERE id = 1 FOR UPDATE"))
    previous = db.scalar(select(seat.c.holder).where(seat.c.id == 1))
    if previous and previous != holder:
        db.execute(delete(sessions).where(sessions.c.user_id == previous))
    if db.scalar(select(seat.c.id)):
        db.execute(update(seat).where(seat.c.id == 1).values(holder=holder))
    else:
        db.execute(seat.insert().values(id=1, holder=holder))
    db.execute(audit.insert().values(actor=None, action="founders.onboarded", time=int(time.time())))
    return ids, others


def seed_test(db):
    credentials = []
    for i, name in enumerate(["Nora", "Amir", "Leila", "Omar"], 1):
        email = name.lower() + "@masara.test"
        password = secrets.token_urlsafe(24)
        db.execute(
            users.insert().values(
                id=i, email=email, name=name, password_hash=hasher.hash(password),
                founder=True, admin=i == 2, active=True,
            )
        )
        credentials.append(dict(email=email, password=password, designation=["Finance founder", "System administrator", "Founder", "Founder"][i - 1]))
    db.execute(seat.insert().values(id=1, holder=1))
    return credentials


def seed():
    target = PRIVATE / (ENV + "-founders.json")
    with create_engine(db_url(True)).begin() as db:
        if db.scalar(select(users.c.id).limit(1)):
            if not target.exists():
                raise RuntimeError("Existing founders have no credential handoff file")
            return
        if ENV == "test":
            credentials = seed_test(db)
        else:
            onboard(db, initial_password())
            credentials = [dict(email=e, designation=t, password="see founder-initial-password.txt") for e, _, t in FOUNDERS]
        target.write_text(json.dumps(credentials, indent=2))


if __name__ == "__main__":
    seed()
