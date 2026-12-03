r"""Make the four Masara founders the only active accounts in the development schema.

Usage: .venv\Scripts\python.exe scripts/onboard_founders.py
Back up first (scripts/backup.py). Existing users are retired, never deleted. The shared initial
password is read from .local/private/founder-initial-password.txt and is never printed.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MASARA_ENV", "development")
from sqlalchemy import create_engine, text  # noqa: E402
from backend.config import ENV, db_url  # noqa: E402
from backend.seed import FOUNDERS, PRIVATE, initial_password, onboard  # noqa: E402


def main():
    if ENV != "development":
        raise SystemExit("Founder onboarding applies to the development schema only; the test schema keeps synthetic accounts.")
    engine = create_engine(db_url(True))
    with engine.begin() as db:
        ids, retired = onboard(db, initial_password())
        # The demonstration metrics table is no longer read by anything.
        db.execute(text("DELETE FROM demo_metrics"))
    (PRIVATE / "development-founders.json").write_text(
        json.dumps([dict(email=e, designation=t, password="see founder-initial-password.txt") for e, _, t in FOUNDERS], indent=2)
    )
    print(f"active founders: {len(ids)}; accounts retired this run: {len(retired)}")


if __name__ == "__main__":
    main()
