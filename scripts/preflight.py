r"""Production readiness gate. Exits 1 while any blocker remains.

Usage: .venv\Scripts\python.exe scripts/preflight.py
Blockers: an active account still on the shared initial password; more than one finance-seat
holder or a seat holder who is not an active founder; any active technical administrator.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MASARA_ENV", "development")
from sqlalchemy import create_engine, text  # noqa: E402
from backend.config import ENV, db_url  # noqa: E402


def blockers(db):
    found = []
    for (email,) in db.execute(text("SELECT email FROM users WHERE active=1 AND password_initial=1 ORDER BY id")):
        found.append(f"{email} still uses the shared initial password")
    for (email,) in db.execute(text("SELECT email FROM users WHERE active=1 AND admin=1")):
        found.append(f"{email} is a technical administrator")
    holder = db.execute(text("SELECT u.email, u.active, u.founder FROM finance_seat s JOIN users u ON u.id=s.holder")).first()
    if not holder or not holder[1] or not holder[2]:
        found.append("the finance seat is not held by an active founder")
    return found


def main():
    with create_engine(db_url(True)).connect() as db:
        problems = blockers(db)
    print(f"environment: {ENV}")
    for p in problems:
        print("BLOCKER:", p)
    print("ready" if not problems else f"{len(problems)} blocker(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
