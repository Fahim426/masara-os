import sys
import time
from pathlib import Path
import httpx


def wait_for(port):
    cert = Path(__file__).resolve().parents[1] / ".local/private/cert.pem"
    with httpx.Client(verify=str(cert), trust_env=False, timeout=2) as client:
        for _ in range(50):
            try:
                if client.get(f"https://127.0.0.1:{port}/admin/login").is_success:
                    return
            except httpx.TransportError:
                pass
            time.sleep(0.2)
    raise SystemExit("Local HTTPS readiness check timed out")


if __name__ == "__main__":
    wait_for(8443)
