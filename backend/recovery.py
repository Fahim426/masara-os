"""Custodian-only local equivalent of delivering an activation or recovery code to its verified owner.

Codes are single use, expire after 20 minutes and are bound to the account's credential epoch, so any
password change, reset or activation invalidates every outstanding code. The code is written to a
private file under ``.local/private`` for out-of-band handoff and is never printed.

    python -m backend.recovery --activate shahin@masaraai.com   # individual first-use activation
    python -m backend.recovery fahim@masaraai.com               # password recovery
    python -m backend.recovery --reset-mfa abner@masaraai.com   # lost authenticator (audited)
"""

import argparse
import secrets
from sqlalchemy import create_engine, select, text, update
from .config import db_url, LOCAL, ENV
from .schema import sessions, users
from .security import digest, now, record

LIFETIME = 1200


def issue(email, purpose="reset"):
    if purpose not in ("reset", "activate"):
        raise ValueError("Unknown purpose")
    token = secrets.token_urlsafe(32)
    with create_engine(db_url(True)).begin() as db:
        row = db.execute(
            select(users.c.id, users.c.credential_epoch, users.c.password_initial)
            .where(users.c.email == email, users.c.active == True)
        ).first()
        if row is None:
            raise ValueError("Unknown local account")
        if purpose == "activate" and not row.password_initial:
            raise ValueError("Account is already activated; issue a recovery code instead")
        db.execute(
            text(
                "INSERT INTO identity_tokens(user_id,digest,expires,purpose,epoch) VALUES(:id,:d,:e,:p,:ep) "
                "ON DUPLICATE KEY UPDATE digest=:d,expires=:e,purpose=:p,epoch=:ep"
            ),
            dict(id=row.id, d=digest(token), e=now() + LIFETIME, p=purpose, ep=row.credential_epoch),
        )
        record(db, "recovery.issued" if purpose == "reset" else "activation.issued", row.id, f"user:{row.id}")
    return token


def reset_mfa(email):
    """Clear a founder's authenticator after identity was verified out of band. Revokes their sessions."""
    with create_engine(db_url(True)).begin() as db:
        uid = db.scalar(select(users.c.id).where(users.c.email == email, users.c.active == True))
        if uid is None:
            raise ValueError("Unknown local account")
        db.execute(
            update(users).where(users.c.id == uid).values(
                mfa_secret=None, mfa_pending=None, mfa_enabled=False, mfa_last_step=0, mfa_recovery=None,
                credential_epoch=users.c.credential_epoch + 1,
            )
        )
        db.execute(sessions.delete().where(sessions.c.user_id == uid))
        record(db, "mfa.reset.custodian", uid, f"user:{uid}", "Authenticator cleared by the custodian")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--activate", action="store_true", help="issue an individual first-use activation code")
    mode.add_argument("--reset-mfa", action="store_true", help="clear the account's authenticator")
    args = parser.parse_args()
    if args.reset_mfa:
        reset_mfa(args.email)
        print("Authenticator cleared and sessions revoked. The founder must enrol again at next sign-in.")
    else:
        purpose = "activate" if args.activate else "reset"
        path = LOCAL / "private" / f"{ENV}-{purpose}-{args.email.split('@')[0]}.txt"
        path.write_text(issue(args.email, purpose))
        print(f"Private 20-minute {purpose} code written to {path}")
