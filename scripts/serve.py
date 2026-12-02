"""Local HTTPS server with workspace-owned graceful stop signal."""

import os
import sys
import threading
import time
from pathlib import Path
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.config import ENV, LOCAL


def serve():
    signal = LOCAL / (ENV + ".stop")
    signal.unlink(missing_ok=True)
    server = uvicorn.Server(
        uvicorn.Config(
            "backend.main:app",
            host="127.0.0.1",
            port=8444 if ENV == "test" else 8443,
            proxy_headers=False,
            timeout_graceful_shutdown=3,
            ssl_certfile=str(LOCAL / "private/cert.pem"),
            ssl_keyfile=str(LOCAL / "private/key.pem"),
        )
    )

    def monitor():
        while not server.should_exit:
            if signal.exists():
                server.should_exit = True
                break
            time.sleep(0.2)

    threading.Thread(target=monitor, daemon=True).start()
    server.run()


if __name__ == "__main__":
    serve()
