"""Validate private uploads before publishing attachment bytes.

Every upload route authenticates the founder (session, origin, CSRF) *before* calling
``read_upload``; business locks are taken only after the bytes are validated and scanned.
Every accepted type, plain text included, is scanned. Scanning fails closed: Windows Defender on Windows, ClamAV (``clamdscan``/``clamscan``) elsewhere,
or the executable named in ``MASARA_SCANNER``.
"""

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote
from fastapi import HTTPException, Request
from .config import LOCAL

TYPES = {
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
LIMIT = 1048576
NAME = re.compile(r"[\w .()-]{1,165}\.(txt|pdf|png|jpe?g)", re.I)
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def scanner_command(path: Path):
    """The fail-closed scanner invocation for this host, or None when no scanner is installed."""
    custom = os.environ.get("MASARA_SCANNER")
    if custom:
        return [custom, str(path)]
    if os.name == "nt":
        exe = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Windows Defender/MpCmdRun.exe"
        return [str(exe), "-Scan", "-ScanType", "3", "-File", str(path), "-DisableRemediation"] if exe.exists() else None
    for name, args in (("clamdscan", ["--no-summary", "--fdpass"]), ("clamscan", ["--no-summary"])):
        exe = shutil.which(name)
        if exe:
            return [exe, *args, str(path)]
    return None


def scan(path: Path):
    command = scanner_command(path)
    if command is None:
        raise HTTPException(503, "File scanner unavailable. Retry later.")
    try:
        verdict = subprocess.run(command, timeout=30, capture_output=True, creationflags=HIDDEN)
    except (OSError, subprocess.TimeoutExpired):
        raise HTTPException(503, "File scanner unavailable. Retry later.")
    if verdict.returncode or not path.exists():
        raise HTTPException(422, "Scanner could not approve this attachment")


def validate(name, content):
    suffix = Path(name).suffix.lower()
    valid = False
    if suffix == ".txt":
        try:
            data = content.decode("utf8")
            valid = bool(data) and all(ord(c) >= 32 or c in "\r\n\t" for c in data)
        except UnicodeError:
            pass
        if not valid:
            raise HTTPException(422, "Plain UTF-8 text required")
    if suffix == ".pdf":
        valid = content.startswith(b"%PDF-") and b"%%EOF" in content[-1024:]
    if suffix == ".png":
        valid = content.startswith(b"\x89PNG\r\n\x1a\n") and content.endswith(
            b"IEND\xaeB\x60\x82"
        )
    if suffix in (".jpg", ".jpeg"):
        valid = content.startswith(b"\xff\xd8\xff") and content.endswith(b"\xff\xd9")
    if not valid:
        raise HTTPException(422, "File content does not match the selected type")
    with tempfile.TemporaryDirectory(dir=LOCAL / "private") as directory:
        path = Path(directory) / ("upload" + suffix)
        path.write_bytes(content)
        scan(path)


async def read_upload(request: Request):
    """Name, bytes and SHA-256 of a validated upload. Call only after authentication."""
    from starlette.concurrency import run_in_threadpool

    name = unquote(request.headers.get("X-Filename", ""))
    if not NAME.fullmatch(name):
        raise HTTPException(422, "Choose TXT, PDF, PNG or JPEG")
    declared = request.headers.get("content-length")
    if declared and (not declared.isdigit() or int(declared) > LIMIT):
        raise HTTPException(413, "Maximum file size is 1 MiB")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > LIMIT:
            raise HTTPException(413, "Maximum file size is 1 MiB")
        content.extend(chunk)
    data = bytes(content)
    await run_in_threadpool(validate, name, data)
    return name, data, hashlib.sha256(data).hexdigest()


def verified(row, content_key="content"):
    """Bytes of a stored file after checking them against the recorded SHA-256."""
    data = row[content_key]
    expected = row.get("sha256") if hasattr(row, "get") else row["sha256"]
    if not expected or hashlib.sha256(data).hexdigest() != expected:
        raise HTTPException(409, "The stored file failed its integrity check. It has not been served")
    return data
