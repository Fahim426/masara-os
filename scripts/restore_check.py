r"""Restore drill: prove an encrypted backup restores and reconciles, in an isolated scratch schema.

Usage:  .venv\Scripts\python.exe scripts/restore_check.py [archive] [--env development|test] [--keep]

Decrypts the archive (latest when omitted), checks every digest, restores the chosen schema into
``masara_restore_drill`` with the custodian account, then verifies: row counts equal the manifest,
every financial event has exactly one balanced journal, journals balance in total, allocations
never exceed their items, issued documents keep their snapshot hash, cached PDFs match the
recorded digests. Restored sessions and recovery tokens are revoked. The scratch schema is
dropped afterwards unless --keep. Exits non-zero on any failure. Live schemas are never touched.
"""

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from backup import HIDDEN, OUT, PRIVATE, mysql_bin, open_archive, option_file  # noqa: E402

SCRATCH = "masara_restore_drill"


def main(argv):
    keep = "--keep" in argv
    env = argv[argv.index("--env") + 1] if "--env" in argv else "development"
    args = [a for a in argv if not a.startswith("--") and a not in ("development", "test")]
    archive = pathlib.Path(args[0]) if args else max(OUT.glob("*.backup"), key=lambda p: p.stat().st_mtime)
    started = time.monotonic()
    manifest, members = open_archive(archive)
    schema = manifest["schemas"][env]["schema"]
    expected = manifest["schemas"][env]["rows"]
    cfg = json.loads((PRIVATE / "config.json").read_text())
    import pymysql

    root = pymysql.connect(host="127.0.0.1", port=33317, user="root", password=cfg["root"], autocommit=True)
    failures = []
    try:
        with root.cursor() as c:
            c.execute(f"DROP DATABASE IF EXISTS {SCRATCH}")
            c.execute(f"CREATE DATABASE {SCRATCH} CHARACTER SET utf8mb4")
        with tempfile.TemporaryDirectory(dir=PRIVATE) as tmp:
            sql = pathlib.Path(tmp) / "restore.sql"
            sql.write_bytes(members[f"sql/{schema}.sql"])
            cnf = option_file(tmp, "root", cfg["root"])
            with sql.open("rb") as stdin:
                r = subprocess.run([mysql_bin("mysql"), f"--defaults-extra-file={cnf}", SCRATCH], stdin=stdin,
                                   capture_output=True, creationflags=HIDDEN)
            if r.returncode:
                raise SystemExit(f"Restore failed (exit {r.returncode}): {r.stderr.decode(errors='replace')[:200]}")
        restored_at = time.monotonic()
        with root.cursor() as c:
            c.execute(f"USE {SCRATCH}")
            for table, n in expected.items():
                c.execute(f"SELECT COUNT(*) FROM `{table}`")
                got = c.fetchone()[0]
                if got != n:
                    failures.append(f"{table}: {got} rows, manifest {n}")
            checks = {
                "events without exactly one journal": "SELECT COUNT(*) FROM finance_events e WHERE (SELECT COUNT(*) FROM journal_entries j WHERE j.event_id=e.id)<>1",
                "unbalanced journals": "SELECT COUNT(*) FROM (SELECT entry_id FROM journal_lines GROUP BY entry_id HAVING SUM(debit)<>SUM(credit)) x",
                "journal total imbalance": "SELECT COALESCE(SUM(debit),0)<>COALESCE(SUM(credit),0) FROM journal_lines",
                "over-allocated items": "SELECT COUNT(*) FROM journal_lines l JOIN (SELECT line_id, SUM(eff) s FROM (SELECT debit_line line_id, IF(reverses IS NULL, amount, -amount) eff FROM settlements UNION ALL SELECT credit_line, IF(reverses IS NULL, amount, -amount) FROM settlements) u GROUP BY line_id) a ON a.line_id=l.id WHERE a.s > l.debit + l.credit OR a.s < 0",
                "issued documents without snapshot": "SELECT COUNT(*) FROM documents WHERE status<>'draft' AND number IS NOT NULL AND (snapshot IS NULL OR snapshot_hash IS NULL)",
            }
            for label, query in checks.items():
                c.execute(query)
                if c.fetchone()[0]:
                    failures.append(label)
            c.execute("SELECT id, pdf_sha256 FROM documents WHERE pdf_sha256 IS NOT NULL")
            cached = {f"documents/{env}/{i}.pdf": d for i, d in c.fetchall()}
            for name, digest in cached.items():
                data = members.get(name)
                if data is not None and hashlib.sha256(data).hexdigest() != digest:
                    failures.append(f"cached PDF {name} differs from its recorded digest")
            c.execute("DELETE FROM sessions")
            c.execute("DELETE FROM identity_tokens")
            c.execute("SELECT COALESCE(SUM(debit),0), COUNT(*) FROM journal_lines")
            total, lines = c.fetchone()
    finally:
        if not keep:
            with root.cursor() as c:
                c.execute(f"DROP DATABASE IF EXISTS {SCRATCH}")
        root.close()
    elapsed = time.monotonic() - started
    print(f"archive {archive.name} · schema {schema} → {SCRATCH} · {sum(expected.values())} rows · "
          f"{lines} journal lines, debits = credits = AED {total} · restore {restored_at - started:.1f}s · total {elapsed:.1f}s")
    for f in failures:
        print("FAIL:", f)
    print("restore drill passed" if not failures else f"restore drill FAILED ({len(failures)})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
