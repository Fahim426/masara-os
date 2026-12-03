r"""Dump both local schemas to .local/backups before a migration or data change.

Usage: .venv\Scripts\python.exe scripts/backup.py <label>
Credentials are read from .local/private/config.json and written only to a temporary option file
that is deleted immediately. Nothing is printed except file names and sizes.
"""

import datetime
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
DUMP = r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe"


def main(label):
    cfg = json.loads((ROOT / ".local/private/config.json").read_text())
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = ROOT / ".local" / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    for env in ("development", "test"):
        with tempfile.TemporaryDirectory() as tmp:
            cnf = pathlib.Path(tmp) / "my.cnf"
            cnf.write_text(f"[client]\nuser=migration_{env}\npassword={cfg['migration_' + env]}\nhost=127.0.0.1\nport=33317\n")
            out = out_dir / f"masara_phase1_{env}-{label}-{stamp}.sql"
            r = subprocess.run([DUMP, f"--defaults-extra-file={cnf}", "--single-transaction", "--routines", "--triggers", "--no-tablespaces", "masara_phase1_" + env, f"--result-file={out}"], capture_output=True, text=True)
        print(env, r.returncode, out.stat().st_size if out.exists() else None, r.stderr[:120])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "manual")
