"""Production startup, onboarding and financial cutover checks."""
import tempfile
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import text

from migrations.release_0012 import READINESS
from .config import LOCAL
from .crm_files import scan

MESSAGES = {
    "roster_ok": "Verify the four approved founder identities, administrator flags and finance seat",
    "identities_ok": "Complete individual activation and MFA enrollment for every active founder",
    "statutory_ok": "Record the legal name, registered address, country, approved tax policy and cutover date",
    "openings_ok": "The finance founder must approve the reconciled openings for this profile and opening ledger",
    "advances_ok": "Review the historical advance exceptions in advance_history_issues",
}


def state(db):
    row = db.execute(text(READINESS)).mappings().one_or_none()
    return dict(row or {})


def blockers(status, *, opening=False):
    return [msg for key, msg in MESSAGES.items() if not status.get(key) and not (opening and key == "openings_ok")]


def host_blockers():
    found = []
    private = LOCAL / "private"
    try:
        with tempfile.TemporaryDirectory(dir=private) as directory:
            probe = Path(directory) / "probe.txt"
            probe.write_text("MASARA OS scanner probe\n")
            scan(probe)
    except (HTTPException, OSError):
        found.append("The scanner could not complete its local probe")
    key = private / "backup.key"
    if not key.is_file() or key.stat().st_size != 32:
        found.append("A 256-bit backup key is required")
    if not (private / "production-runtime.json").is_file():
        found.append("A production runtime profile is required")
    return found


def posting(db, kind, day):
    status = state(db)
    cutover = status.get("cutover_date")
    opening = kind in ("opening", "opening_reversal")
    if cutover and not opening and day < cutover:
        raise HTTPException(422, "The posting date precedes cutover")
    if cutover and kind == "opening" and day > cutover:
        raise HTTPException(422, "Opening balances must be dated on or before cutover")
    problems = blockers(status, opening=opening)
    if problems:
        raise HTTPException(409, ". ".join(problems))
