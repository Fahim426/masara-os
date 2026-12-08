r"""Encrypted, verifiable backup of both local schemas and the issued-document cache.

Usage:  .venv\Scripts\python.exe scripts/backup.py <label> [--env development --env test | --env production]
        .venv\Scripts\python.exe scripts/backup.py --verify <file>

One archive holds a consistent dump per schema (routines, triggers, BLOBs as hex, one row per
INSERT), every cached issued PDF and a manifest with SHA-256 digests and per-table row counts.
Row counts are taken from the dump itself, so they describe the same instant as the data. The
backup fails if any issued document records a PDF digest whose file is missing or differs.
Without --env the local development and test schemas are backed up; on the production host pass
--env production (connection from production-runtime.json). The archive is sealed
with AES-256-GCM. The key lives in .local/private/backup.key, created on first use; copy it to
offline custody separately from the archives (losing it makes every archive unreadable).
Any failed step exits non-zero and leaves no partial archive. Nothing secret is printed.
Restore drills: scripts/restore_check.py.
"""

import argparse
import datetime
import hashlib
import io
import json
import os
import pathlib
import secrets
import shutil
import subprocess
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
    if not exe and os.name != "nt":  # keg-only Homebrew and the Oracle macOS installer are not on PATH
        for brewed in ("/opt/homebrew/opt/mysql@8.0/bin", "/usr/local/opt/mysql@8.0/bin", "/usr/local/mysql/bin"):
            if (pathlib.Path(brewed) / name).exists():
                base = pathlib.Path(brewed)
                break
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


def option_file(directory, user, password, host="127.0.0.1", port=33317):
    cnf = pathlib.Path(directory) / "client.cnf"
    fields = dict(user=user, password=password, host=host, port=int(port))
    cnf.write_text("[client]\n" + "".join(f"{name}={json.dumps(value, ensure_ascii=False)}\n" for name, value in fields.items()), encoding="utf8")
    return cnf


def target(env):
    """Schema name, host and port for an environment (production reads its runtime profile)."""
    profile = PRIVATE / f"{env}-runtime.json"
    cfg = json.loads(profile.read_text()) if profile.exists() else {}
    return cfg.get("db_name") or "masara_phase1_" + env, cfg.get("db_host", "127.0.0.1"), int(cfg.get("db_port", 33317))


def sql_values(text_):
    """Split one dumped ``VALUES (...)`` tuple into Python values (str, None or the raw token)."""
    out, i, n = [], 0, len(text_)
    while i < n:
        ch = text_[i]
        if ch in " ,":
            i += 1
        elif ch == "'":
            buf, i = [], i + 1
            while text_[i] != "'":
                if text_[i] == "\\":
                    nxt = text_[i + 1]
                    buf.append({"n": "\n", "r": "\r", "t": "\t", "0": "\0", "Z": "\x1a"}.get(nxt, nxt))
                    i += 2
                else:
                    buf.append(text_[i])
                    i += 1
            out.append("".join(buf))
            i += 1
        else:
            j = i
            while j < n and text_[j] != ",":
                j += 1
            token = text_[i:j].strip()
            out.append(None if token == "NULL" else token)
            i = j
    return out


def dump_rows(sql: bytes):
    """(row counts per table, {table: [dict rows]} for documents) read from one dump."""
    counts, documents = {}, []
    for raw in sql.split(b"\n"):
        if raw.startswith(b"CREATE TABLE `"):
            counts.setdefault(raw.split(b"`")[1].decode(), 0)
        if not raw.startswith(b"INSERT INTO `"):
            continue
        table = raw.split(b"`")[1].decode()
        counts[table] = counts.get(table, 0) + 1
        if table == "documents":
            line = raw.decode("utf-8")
            cols = [c.strip(" `") for c in line[line.index("(") + 1:line.index(") VALUES (")].split(",")]
            values = sql_values(line[line.index(") VALUES (") + 10:line.rstrip().rindex(")")])
            documents.append(dict(zip(cols, values)))
    return counts, documents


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


def create(label, envs=SCHEMAS):
    if not envs or not set(envs) <= {"development", "test", "production"}:
        raise ValueError("Choose a supported backup environment")
    if not label or any(not (c.isalnum() or c in "-_") for c in label):
        raise ValueError("Use letters, numbers, dashes or underscores for the backup label")
    cfg = json.loads((PRIVATE / "config.json").read_text())
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    OUT.mkdir(parents=True, exist_ok=True)
    files, manifest = {}, {"created": stamp, "label": label, "schemas": {}, "files": {}}
    dump = mysql_bin("mysqldump")
    referenced = {}
    with tempfile.TemporaryDirectory(dir=PRIVATE) as tmp:
        for env in envs:
            user = "migration_" + env
            schema, host, port = target(env)
            if user not in cfg:
                raise SystemExit(f"No custodian credentials for {env}")
            cnf = option_file(tmp, user, cfg[user], host, port)
            out = pathlib.Path(tmp) / f"{schema}.sql"
            r = subprocess.run(
                [dump, f"--defaults-extra-file={cnf}", "--single-transaction", "--routines", "--triggers", "--hex-blob",
                 "--skip-extended-insert", "--complete-insert", "--no-tablespaces", "--set-gtid-purged=OFF", schema,
                 f"--result-file={out}"],
                capture_output=True, text=True, creationflags=HIDDEN,
            )
            if r.returncode or not out.exists() or b"-- Dump completed" not in out.read_bytes()[-200:]:
                raise SystemExit(f"Dump of {env} failed (exit {r.returncode})")
            data = out.read_bytes()
            counts, documents = dump_rows(data)
            files[f"sql/{schema}.sql"] = data
            manifest["schemas"][env] = {"schema": schema, "rows": counts}
            for d in documents:
                if d.get("pdf_sha256"):
                    referenced[f"documents/{env}/{d['id']}.pdf"] = d["pdf_sha256"]
    for env in envs:
        for path in sorted((DOCS / env).rglob("*")):
            if path.is_file() and "quarantine" not in path.parts and not path.name.startswith("."):
                files["documents/" + path.relative_to(DOCS).as_posix()] = path.read_bytes()
    missing = [n for n, digest in referenced.items() if n not in files or hashlib.sha256(files[n]).hexdigest() != digest]
    if missing:
        raise SystemExit(f"{len(missing)} issued PDF(s) recorded in the database are missing or differ from their digest "
                         f"(first: {missing[0]}). Restore them before backing up; nothing was written.")
    manifest["pdfs"] = referenced
    manifest["files"] = {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:") as tar:
        for name, data in {"manifest.json": json.dumps(manifest, indent=1).encode(), **files}.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    archive = OUT / f"masara-{label}-{stamp}.backup"
    partial = archive.with_suffix(".partial")
    partial.write_bytes(seal(buf.getvalue()))
    open_archive(partial)  # prove it decrypts and every digest matches before publishing it
    os.replace(partial, archive)
    rows = {env: sum(m["rows"].values()) for env, m in manifest["schemas"].items()}
    print(f"backup {archive.name} {archive.stat().st_size} bytes · files {len(files)} · rows {rows}")
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create or verify an encrypted MASARA OS backup")
    parser.add_argument("label", nargs="?", default="manual")
    parser.add_argument("--env", action="append", choices=(*SCHEMAS, "production"))
    parser.add_argument("--verify", type=pathlib.Path)
    args = parser.parse_args()
    if args.verify:
        m, members = open_archive(args.verify)
        print(f"verified {args.verify.name}: {len(members)} files, label {m['label']}, created {m['created']}")
    else:
        create(args.label, args.env or SCHEMAS)
