r"""Production readiness gate. Exits 1 while any blocker remains.

Usage: set MASARA_ENV explicitly (production on the production host), then
       .venv\Scripts\python.exe scripts/preflight.py

Blockers:
* the active roster is not exactly the four approved founders (backend/seed.py FOUNDERS), all
  marked founder, none a technical administrator;
* the finance seat is not held by shahin@masaraai.com;
* any founder has not activated an individual password or has not enrolled two-factor;
* the company profile has no accountant-approved tax-policy reference or cutover date;
* no file scanner that actually scans a harmless probe file, backup key or production runtime
  profile is available on this host.

The environment is never assumed: without MASARA_ENV the check refuses to run.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if not os.environ.get("MASARA_ENV"):
    print("Set MASARA_ENV explicitly (production on the production host). Nothing was checked.")
    sys.exit(2)
from sqlalchemy import create_engine, text  # noqa: E402
from backend.config import ENV, LOCAL, db_url  # noqa: E402
from backend.crm_files import scan  # noqa: E402
from backend.seed import FOUNDERS  # noqa: E402

ROSTER = {email for email, _, _ in FOUNDERS}
SEAT = FOUNDERS[0][0]


def blockers(db):
    found = []
    active = {r.email: r for r in db.execute(text(
        "SELECT email, founder, admin, password_initial, mfa_enabled FROM users WHERE active=1"))}
    for email in sorted(ROSTER - active.keys()):
        found.append(f"{email} is not an active account")
    for email in sorted(active.keys() - ROSTER):
        found.append(f"{email} is active but is not one of the four approved founders")
    for email, r in sorted(active.items()):
        if email not in ROSTER:
            continue
        if not r.founder:
            found.append(f"{email} is not marked as a founder")
        if r.admin:
            found.append(f"{email} is a technical administrator")
        if r.password_initial:
            found.append(f"{email} has not activated an individual password")
        if not r.mfa_enabled:
            found.append(f"{email} has not enrolled two-factor authentication")
    holder = db.scalar(text("SELECT u.email FROM finance_seat s JOIN users u ON u.id=s.holder WHERE u.active=1"))
    if holder != SEAT:
        found.append(f"the finance seat is held by {holder or 'nobody'}, not {SEAT}")
    profile = db.execute(text("SELECT tax_policy_ref, cutover_date FROM company_profile WHERE id=1")).first()
    if not profile or not profile.tax_policy_ref:
        found.append("no accountant-approved tax policy reference is recorded in the company profile")
    if not profile or not profile.cutover_date:
        found.append("no cutover date is recorded in the company profile")
    return found


def host_blockers():
    found = []
    import tempfile
    from fastapi import HTTPException

    try:
        with tempfile.TemporaryDirectory(dir=LOCAL / "private") as directory:
            probe = Path(directory) / "probe.txt"
            probe.write_text("MASARA OS scanner probe
")
            scan(probe)
    except HTTPException as err:
        found.append(f"the malware scanner did not scan a harmless probe file ({err.detail}); uploads fail closed")
    if not (LOCAL / "private" / "backup.key").exists():
        found.append("no backup key exists; run scripts/backup.py and store the key off-host")
    if not (LOCAL / "private" / "production-runtime.json").exists():
        found.append("no production runtime profile (.local/private/production-runtime.json) is configured")
    return found


def main():
    with create_engine(db_url(True)).connect() as db:
        problems = blockers(db) + host_blockers()
    print(f"environment: {ENV}")
    for p in problems:
        print("BLOCKER:", p)
    print("ready" if not problems else f"{len(problems)} blocker(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
