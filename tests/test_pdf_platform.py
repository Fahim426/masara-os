"""PDF printing must work on Linux production hosts as well as Windows development machines."""

import json
import os
import shutil
import subprocess
from pathlib import Path
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "print_pdf.mjs"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node is not installed")


def options(**env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("MASARA_PDF_")}
    out = subprocess.run(
        [shutil.which("node"), str(SCRIPT)], capture_output=True, text=True, timeout=30,
        env={**clean, "MASARA_PDF_DRY_RUN": "1", **env},
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_linux_uses_playwright_chromium_without_a_windows_channel():
    o = options(MASARA_PDF_PLATFORM="linux")
    assert o["headless"] is True and "channel" not in o and "executablePath" not in o
    assert o["chromiumSandbox"] is True and "--no-sandbox" not in o["args"]


def test_windows_default_is_edge():
    assert options(MASARA_PDF_PLATFORM="win32")["channel"] == "msedge"


def test_sandbox_is_only_disabled_on_request_and_a_browser_path_wins():
    o = options(MASARA_PDF_PLATFORM="linux", MASARA_PDF_NO_SANDBOX="1")
    assert o["chromiumSandbox"] is False and "--no-sandbox" in o["args"]
    o = options(MASARA_PDF_PLATFORM="win32", MASARA_PDF_BROWSER_PATH="/usr/bin/chromium", MASARA_PDF_CHANNEL="chrome")
    assert o["executablePath"] == "/usr/bin/chromium" and "channel" not in o


def test_documents_embed_local_dm_sans_and_load_nothing_remote():
    from backend import docrender

    css = docrender._font_css()
    assert css.count("data:font/woff2") >= 8 and "DM Sans" in css and "Inter" not in css
    assert "http://" not in css and "https://" not in css
