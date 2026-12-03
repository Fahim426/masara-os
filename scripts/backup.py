r"""Encrypted, verifiable backup of both local schemas and the issued-document cache.

Usage:  .venv\Scripts\python.exe scripts/backup.py <label>
        .venv\Scripts\python.exe scripts/backup.py --verify <file>

One archive holds a consistent dump per schema (routines, triggers, BLOBs as hex), every cached
issued PDF and a manifest with SHA-256 digests and per-table row counts. The archive is sealed
with AES-256-GCM. The key lives in .local/private/backup.key, created on first use; copy it to
offline custody separately from the archives (losing it makes every archive unreadable).
Any failed step exits non-zero and leaves no partial archive. Nothing secret is printed.
Restore drills: scripts/restore_check.py.
"""

import datetime
import hashlib
import io
import json
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = pathlib.Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".local" / "private"
OUT = ROOT / ".local" / "backups"
DOCS = ROOT / ".local" / "documents"
MAGIC = b"MASARA-BACKUP-1\n"
SCHEMAS = ("development", "test")
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def mysql_bin(name):
    found = shutil.which(name)
    if found:
        return found
    exe = os.getenv("MASARA_MYSQLD")
    base = pathlib.Path(exe).parent if exe else pathlib.Path(r"C:\Program Files\MySQL\MySQL Server 8.0\bin")
    path = base / (name + (".exe" if os.name == "nt" else ""))
    if not path.exists():
        raise SystemExit(f"{name} not found")
    return str(path)


def key():
    path = PRIVATE / "backup.key"
    if not path.exists():
        path.write_bytes(secrets.token_bytes(32))
    data = path.read_bytes()
    if len(data) != 32:
        raise SystemExit("backup.key is not a 256-bit key")
    return data


def option_file(directory, user, password):
    cnf = pathlib.Path(directory) / "client.cnf"
    cnf.write_text(f"[client]\nuser={user}\npassword={password}\nhost=127.0.0.1\nport=33317\n")
    return cnf


def table_counts(user, password, schema):
    import pymysql

    with pymysql.connect(host="127.0.0.1", port=33317, user=user, password=password, database=schema) as conn, conn.cursor() as c:
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=%s AND table_type='BASE TABLE'", (schema,))
        names = sorted(r[0] for r in c.fetchall())
        counts = {}
        for n in names:
            c.execute(f"SELECT COUNT(*) FROM `{n}`")
            counts[n] = c.fetchone()[0]
        return counts


def seal(payload: bytes) -> bytes:
    nonce = secrets.token_bytes(12)
    return MAGIC + nonce + AESGCM(key()).encrypt(nonce, payload, MAGIC)


def unseal(blob: bytes) -> bytes:
    if not blob.startswith(MAGIC):
        raise SystemExit("Not a MASARA backup archive")
    nonce, body = blob[len(MAGIC):len(MAGIC) + 12], blob[len(MAGIC) + 12:]
    return AESGCM(key()).decrypt(nonce, body, MAGIC)


def open_archive(path):
    """Decrypt, check every member against the manifest and return (manifest, members)."""
    raw = unseal(pathlib.Path(path).read_bytes())
    members = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for m in tar.getmembers():
            if not m.isfile() or m.name.startswith(("/", "..")) or ".." in pathlib.PurePosixPath(m.name).parts:
                raise SystemExit("Unsafe archive member")
            members[m.name] = tar.extractfile(m).read()
    manifest = json.loads(members.pop("manifest.json"))
    for name, digest in manifest["files"].items():
        if hashlib.sha256(members.get(name, b"")).hexdigest() != digest:
            raise SystemExit(f"Digest mismatch: {name}")
    if set(members) != set(manifest["files"]):
        raise SystemExit("Archive members differ from the manifest")
    return manifest, members


def create(label):
    cfg = json.loads((PRIVATE / "config.json").read_text())
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    OUT.mkdir(parents=True, exist_ok=True)
    files, manifest = {}, {"created": stamp, "label": label, "schemas": {}, "files": {}}
    dump = mysql_bin("mysqldump")
    with tempfile.TemporaryDirectory(dir=PRIVATE) as tmp:
        for env in SCHEMAS:
            user, schema = "migration_" + env, "masara_phase1_" + env
            cnf = option_file(tmp, user, cfg[user])
            out = pathlib.Path(tmp) / f"{schema}.sql"
            counts = table_counts(user, cfg[user], schema)
            r = subprocess.run(
                [dump, f"--defaults-extra-file={cnf}", "--single-transaction", "--routines", "--triggers", "--hex-blob",
                 "--no-tablespaces", "--set-gtid-purged=OFF", schema, f"--result-file={out}"],
                capture_output=True, text=True, creationflags=HIDDEN,
            )
            if r.returncode or not out.exists() or b"-- Dump completed" not in out.read_bytes()[-200:]:
                raise SystemExit(f"Dump of {env} failed (exit {r.returncode})")
            files[f"sql/{schema}.sql"] = out.read_bytes()
            manifest["schemas"][env] = {"schema": schema, "rows": counts}
    if DOCS.exists():
        for path in sorted(DOCS.rglob("*")):
            if path.is_file():
                files["documents/" + path.relative_to(DOCS).as_posix()] = path.read_bytes()
    manifest["files"] = {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:") as tar:
        for name, data in {"manifest.json": json.dumps(manifest, indent=1).encode(), **files}.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    target = OUT / f"masara-{label}-{stamp}.backup"
    partial = target.with_suffix(".partial")
    partial.write_bytes(seal(buf.getvalue()))
    open_archive(partial)  # prove it decrypts and every digest matches before publishing it
    os.replace(partial, target)
    rows = {env: sum(m["rows"].values()) for env, m in manifest["schemas"].items()}
    print(f"backup {target.name} {target.stat().st_size} bytes · files {len(files)} · rows {rows}")
    return target


if __name__ == "__main__":
    if sys.argv[1:2] == ["--verify"]:
        m, members = open_archive(sys.argv[2])
        print(f"verified {pathlib.Path(sys.argv[2]).name}: {len(members)} files, label {m['label']}, created {m['created']}")
    else:
        create(sys.argv[1] if len(sys.argv) > 1 else "manual")
