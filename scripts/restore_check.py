r"""Restore drill: prove an encrypted backup restores and reconciles, in an isolated scratch schema.

Usage:  .venv\Scripts\python.exe scripts/restore_check.py [archive] [--env development|test|production] [--target-profile path] [--keep]

Decrypts the archive (latest when omitted), checks every digest, restores the chosen schema into
a uniquely named scratch database with the custodian account, then verifies: row counts equal the manifest,
every financial event has exactly one balanced journal, journals balance in total, allocations
never exceed their items, every issued document's snapshot re-hashes to its recorded hash, and
every PDF digest recorded in the database has its file in the archive, which is restored to a
scratch folder and re-read to match. Restored sessions and recovery tokens are revoked. The
scratch schema and folder are dropped afterwards unless --keep. Exits non-zero on any failure.
Live schemas and the live document folder are never touched.
"""

import argparse
import hashlib
import uuid
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from backup import HIDDEN, OUT, PRIVATE, mysql_bin, open_archive, option_file  # noqa: E402


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("archive", nargs="?", type=pathlib.Path)
    parser.add_argument("--env", choices=("development", "test", "production"), default="development")
    parser.add_argument("--target-profile", type=pathlib.Path, help="Private drill connection JSON with host, port, user, password and optional ssl_ca")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args(argv)
    env = args.env
    archive = args.archive or max(OUT.glob("*.backup"), key=lambda p: p.stat().st_mtime)
    scratch = "masara_restore_" + uuid.uuid4().hex
    started = time.monotonic()
    manifest, members = open_archive(archive)
    schema = manifest["schemas"][env]["schema"]
    expected = manifest["schemas"][env]["rows"]
    if args.target_profile:
        cfg = json.loads(args.target_profile.read_text())
    else:
        local = json.loads((PRIVATE / "config.json").read_text())
        cfg = dict(host="127.0.0.1", port=33317, user="root", password=local["root"])
    import pymysql

    tls = {}
    client_tls = []
    if cfg.get("ssl_ca"):
        tls = dict(ssl_ca=cfg["ssl_ca"], ssl_verify_cert=True, ssl_verify_identity=True)
        client_tls = ["--ssl-mode=VERIFY_IDENTITY", "--ssl-ca=" + cfg["ssl_ca"]]
    elif cfg["host"] not in ("127.0.0.1", "::1", "localhost"):
        raise SystemExit("A remote drill target requires its trusted ssl_ca")
    root = pymysql.connect(**{k: cfg[k] for k in ("host", "port", "user", "password")}, **tls, autocommit=True)
    published = PRIVATE.parent / "restore-drill" / scratch / env
    created = False
    failures = []
    try:
        with root.cursor() as c:
            c.execute(f"CREATE DATABASE {scratch} CHARACTER SET utf8mb4")
            created = True
        with tempfile.TemporaryDirectory(dir=PRIVATE) as tmp:
            sql = pathlib.Path(tmp) / "restore.sql"
            sql.write_bytes(members[f"sql/{schema}.sql"])
            cnf = option_file(tmp, cfg["user"], cfg["password"], cfg["host"], cfg["port"])
            with sql.open("rb") as stdin:
                r = subprocess.run([mysql_bin("mysql"), f"--defaults-extra-file={cnf}", *client_tls, scratch], stdin=stdin,
                                   capture_output=True, creationflags=HIDDEN)
            if r.returncode:
                raise SystemExit(f"Restore failed (exit {r.returncode}): {r.stderr.decode(errors='replace')[:200]}")
        restored_at = time.monotonic()
        with root.cursor() as c:
            c.execute(f"USE {scratch}")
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
            c.execute("SELECT number, snapshot, snapshot_hash FROM documents WHERE status<>'draft' AND snapshot IS NOT NULL")
            for number, snap, recorded in c.fetchall():
                again = hashlib.sha256(json.dumps(json.loads(snap), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                if again != recorded:
                    failures.append(f"document {number}: snapshot does not re-hash to its recorded hash")
            c.execute("SELECT id, pdf_sha256 FROM documents WHERE pdf_sha256 IS NOT NULL")
            cached = {f"documents/{env}/{i}.pdf": d for i, d in c.fetchall()}
            published.mkdir(parents=True)
            for name, digest in cached.items():
                data = members.get(name)
                if data is None:
                    failures.append(f"issued PDF {name} is recorded in the database but missing from the archive")
                    continue
                path = published / pathlib.PurePosixPath(name).name
                path.write_bytes(data)
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    failures.append(f"restored PDF {name} differs from its recorded digest")
            c.execute("DELETE FROM sessions")
            c.execute("DELETE FROM identity_tokens")
            c.execute("SELECT COALESCE(SUM(debit),0), COUNT(*) FROM journal_lines")
            total, lines = c.fetchone()
    finally:
        if created and not args.keep:
            with root.cursor() as c:
                c.execute(f"DROP DATABASE IF EXISTS {scratch}")
            shutil.rmtree(published.parent, ignore_errors=True)
        root.close()
    elapsed = time.monotonic() - started
    print(f"archive {archive.name} · schema {schema} -> {scratch} · {sum(expected.values())} rows · "
          f"{lines} journal lines, debits = credits = AED {total} · {len(cached)} issued PDF(s) restored and verified · "
          f"restore {restored_at - started:.1f}s · total {elapsed:.1f}s")
    for f in failures:
        print("FAIL:", f)
    print("restore drill passed" if not failures else f"restore drill FAILED ({len(failures)})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
