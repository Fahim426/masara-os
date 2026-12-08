"""Run against the isolated test schema and stop the owned HTTPS server."""

import os
import socket
import subprocess
import sys
from pathlib import Path
from ready import wait_for

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["MASARA_ENV"] = "test"
from backend.config import LOCAL, db_url, engine
from backend.schema import limits
from sqlalchemy import create_engine

sys.path.insert(0, str(ROOT / "tests"))
from ledger_reset import wipe


def reset_books():
    """Empty the test schema's finance books so every spec starts from the same known state."""
    with engine.begin() as db:
        db.execute(limits.delete())
    admin = create_engine(db_url(True))
    try:
        wipe(admin)
    finally:
        admin.dispose()


def main():
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8444)) == 0:
            raise RuntimeError("Test port 8444 already in use")
    with (LOCAL / "test-api.log").open("w") as log:
        server = subprocess.Popen(
            [sys.executable, "scripts/serve.py"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    try:
        wait_for(8444)
        # Each spec file runs on its own freshly emptied books, so no spec depends on another's data or order.
        # Arguments are Playwright filters; with none, every spec file runs in turn.
        specs = sys.argv[1:] or [p.name for p in sorted((ROOT / "frontend" / "e2e").glob("*.spec.ts"))]
        failed = 0
        for spec in specs:
            reset_books()
            code = subprocess.run(
                ["node", "node_modules/@playwright/test/cli.js", "test", spec],
                cwd=ROOT / "frontend",
            ).returncode
            failed = failed or code
        return failed
    finally:
        (LOCAL / "test.stop").touch()
        server.wait(timeout=15)


if __name__ == "__main__":
    sys.exit(main())
