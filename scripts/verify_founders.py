r"""Sign in as each real founder against the running development server and check permissions.

Usage: .venv\Scripts\python.exe scripts/verify_founders.py
Read-only except for one deliberately refused finance write per founder. Passwords come from
.local/private/founder-initial-password.txt and are never printed. Exit code 1 on any failure.
"""

import sys
import uuid
import warnings
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://127.0.0.1:8443"
PASSWORD = (ROOT / ".local/private/founder-initial-password.txt").read_text().strip()
EXPECTED = {
    "shahin@masaraai.com": ("Shahin", "Co-founder", True),
    "fahim@masaraai.com": ("Fahim", "Co-founder", False),
    "abner@masaraai.com": ("Abner", "Co-founder", False),
    "hafiz@masaraai.com": ("Hafiz", "Co-founder & CEO", False),
}
RETIRED = ["nora@masara.test", "amir@masara.test", "leila@masara.test", "omar@masara.test"]


def login(email, password):
    c = httpx.Client(base_url=BASE, verify=False, headers={"origin": BASE})
    token = c.get("/api/erp/v1/auth/challenge").json()["csrf"]
    r = c.post("/api/erp/v1/auth/login", json={"email": email, "password": password}, headers={"x-csrf-token": token})
    return c, r


def main():
    warnings.simplefilter("ignore")
    bad = []

    def check(ok, text):
        print(("ok   " if ok else "FAIL ") + text)
        if not ok:
            bad.append(text)

    for email, (name, title, seat) in EXPECTED.items():
        c, r = login(email, PASSWORD)
        if r.status_code != 200:
            check(False, f"{email}: login returned {r.status_code}")
            continue
        me = c.get("/api/erp/v1/me").json()
        check(me["name"] == name and me["title"] == title, f"{email}: identity {name}, {title}")
        check(me["founder"] and not me["admin"], f"{email}: founder, no technical administration")
        check(me["canReadFinance"] and me["canWriteFinance"] == seat, f"{email}: finance read yes, write {'yes' if seat else 'no'}")
        h = {"x-csrf-token": me["csrf"], "Idempotency-Key": str(uuid.uuid4())}
        # The finance founder is sent an empty body (rejected by validation) so nothing is ever posted.
        income = {} if seat else {"date": "2026-12-01", "amount": "10.00", "description": "Not allowed", "treatment": "received"}
        write = c.post("/api/erp/v1/finance/transactions/income", headers=h, json=income)
        check((write.status_code in (403,)) == (not seat), f"{email}: income posting {'allowed past authorization' if seat else 'refused (403)'}")
        invoice = {} if seat else {"client_id": 1, "inv_type": "advance", "lines": [{"title": "x", "rate": "10.00"}]}
        inv = c.post("/api/erp/v1/billing/invoices", headers={**h, "Idempotency-Key": str(uuid.uuid4())}, json=invoice)
        check((inv.status_code == 403) == (not seat), f"{email}: invoice creation {'reaches validation' if seat else 'refused (403)'}")
        req = c.get("/api/erp/v1/finance/requests")
        check(req.status_code == 200, f"{email}: can read expense requests")
        check(c.get("/api/erp/v1/reports/catalog").status_code == 200, f"{email}: can read reports")
    for email in RETIRED:
        _, r = login(email, PASSWORD)
        check(r.status_code == 401, f"{email}: retired account cannot sign in")
    print("all checks passed" if not bad else f"{len(bad)} failure(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
