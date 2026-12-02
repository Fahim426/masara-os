"""Validate private CRM uploads before publishing attachment bytes."""

import os
import subprocess
import tempfile
from pathlib import Path
from fastapi import HTTPException
from .config import LOCAL

TYPES = {
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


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
        return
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
    scanner = (
        Path(os.environ.get("ProgramFiles", "C:/Program Files"))
        / "Windows Defender/MpCmdRun.exe"
    )
    with tempfile.TemporaryDirectory(dir=LOCAL / "private") as directory:
        path = Path(directory) / ("upload" + suffix)
        path.write_bytes(content)
        try:
            verdict = subprocess.run(
                [
                    str(scanner),
                    "-Scan",
                    "-ScanType",
                    "3",
                    "-File",
                    str(path),
                    "-DisableRemediation",
                ],
                timeout=30,
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise HTTPException(503, "File scanner unavailable. Retry later.")
        if verdict.returncode or not path.exists():
            raise HTTPException(422, "Scanner could not approve this attachment")
