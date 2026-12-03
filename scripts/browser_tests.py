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


def main():
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8444)) == 0:
            raise RuntimeError("Test port 8444 already in use")
    with engine.begin() as db:
        db.execute(limits.delete())
    # Accounting walkthroughs start from empty test books (the test schema only).
    admin = create_engine(db_url(True))
    try:
        wipe(admin)
    finally:
        admin.dispose()
    with (LOCAL / "test-api.log").open("w") as log:
        server = subprocess.Popen(
            [sys.executable, "scripts/serve.py"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    try:
        wait_for(8444)
        return subprocess.run(
            ["node", "node_modules/@playwright/test/cli.js", "test", *sys.argv[1:]],
            cwd=ROOT / "frontend",
        ).returncode
    finally:
        (LOCAL / "test.stop").touch()
        server.wait(timeout=15)


if __name__ == "__main__":
    sys.exit(main())
