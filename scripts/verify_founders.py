r"""Sign in as each real founder against the running development server and check permissions.

Usage: .venv\Scripts\python.exe scripts/verify_founders.py
Checks roster, seat and refusal of the shared password. The initial password comes from
.local/private/founder-initial-password.txt and is never printed. Exit code 1 on any failure.
"""

import sys
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASE = "https://127.0.0.1:8443"
PASSWORD = (ROOT / ".local/private/founder-initial-password.txt").read_text().strip()
EXPECTED = {
    "shahin@masaraai.com": ("Shahin", "Co-founder", True),
    "fahim@masaraai.com": ("Fahim", "Co-founder", False),
    "abner@masaraai.com": ("Abner", "Co-founder", False),
    "hafiz@masaraai.com": ("Hafiz", "Co-founder & CEO", False),
}
RETIRED = ["nora@masara.test", "amir@masara.test", "leila@masara.test", "omar@masara.test"]


@contextmanager
def login(email, password):
    with httpx.Client(base_url=BASE, verify=str(ROOT / ".local/private/cert.pem"), trust_env=False, headers={"origin": BASE}) as c:
        token = c.get("/api/erp/v1/auth/challenge").json()["csrf"]
        r = c.post("/api/erp/v1/auth/login", json={"email": email, "password": password}, headers={"x-csrf-token": token})
        yield c, r


def main():
    bad = []

    def check(ok, text):
        print(("ok   " if ok else "FAIL ") + text)
        if not ok:
            bad.append(text)

    from backend.config import ENV, Session
    from sqlalchemy import text

    if ENV != "development":
        raise SystemExit("Founder verification uses the local development service")
    with Session() as db:
        rows = {row.email: row for row in db.execute(text(
            "SELECT u.email,u.name,u.title,u.founder,u.admin,u.password_initial,(s.holder=u.id) seat "
            "FROM users u JOIN finance_seat s ON s.id=1 WHERE u.active=1"))}
    check(rows.keys() == EXPECTED.keys(), "exact approved active roster")
    for email, (name, title, seat) in EXPECTED.items():
        row = rows.get(email)
        check(bool(row and row.name == name and row.title == title and row.founder and not row.admin and bool(row.seat) == seat),
              f"{email}: identity and seat")
        with login(email, PASSWORD) as (client, result):
            expected_initial = bool(row and row.password_initial)
            check((result.status_code == 403 and result.headers.get("x-account-state") == "activation")
                  if expected_initial else result.status_code == 401, f"{email}: activation state")
            check(client.get("/api/erp/v1/me").status_code == 401, f"{email}: shared password opens no session")
    for email in RETIRED:
        with login(email, PASSWORD) as (_, r):
            check(r.status_code == 401, f"{email}: retired account cannot sign in")
    print("all checks passed" if not bad else f"{len(bad)} failure(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
