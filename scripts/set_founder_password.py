"""Custodian command: give the four founders the shared password in .local/private/founder-initial-password.txt
and let it sign in directly (no individual activation code needed).

Development only. The password is read from the private file and never printed or committed. Every
founder's sessions and outstanding activation/recovery codes are revoked and an audit event is appended.
MFA enrolment is untouched, so the production preflight still blocks until each founder enrols MFA.

    MASARA_ENV=development <venv python> scripts/set_founder_password.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import create_engine, delete, select, text, update  # noqa: E402
from backend.config import ENV, db_url  # noqa: E402
from backend.schema import sessions, users  # noqa: E402
from backend.security import hasher, record  # noqa: E402
from backend.seed import FOUNDERS, PASSWORD_FILE  # noqa: E402


def main():
    if ENV != "development":
        raise SystemExit(f"Refusing to run with MASARA_ENV={ENV}; this command is for the development schema only.")
    if not PASSWORD_FILE.exists() or not PASSWORD_FILE.read_text().strip():
        raise SystemExit(f"Put the shared password in {PASSWORD_FILE} first.")
    password = PASSWORD_FILE.read_text().strip()
    with create_engine(db_url(True)).begin() as db:
        for email, _, _ in FOUNDERS:
            uid = db.scalar(select(users.c.id).where(users.c.email == email, users.c.active == True))  # noqa: E712
            if uid is None:
                raise SystemExit(f"{email} is not an active account. Run scripts/onboard_founders.py first.")
            db.execute(
                update(users).where(users.c.id == uid).values(
                    password_hash=hasher.hash(password), password_initial=False,
                    credential_epoch=users.c.credential_epoch + 1,
                    activated_at=text("COALESCE(activated_at, UTC_TIMESTAMP())"),
                )
            )
            db.execute(delete(sessions).where(sessions.c.user_id == uid))
            db.execute(text("DELETE FROM identity_tokens WHERE user_id = :u"), {"u": uid})
            record(db, "password.set.custodian", uid, f"user:{uid}", "Shared founder password applied by the custodian")
            print(f"{email}: shared password applied")


if __name__ == "__main__":
    main()
