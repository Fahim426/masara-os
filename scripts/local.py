"""Manage only the dedicated loopback instance under this workspace."""

import datetime as dt
import ipaddress
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
import pymysql
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
LOCAL = ROOT / ".local"
PRIVATE = LOCAL / "private"
DATA = LOCAL / "mysql-data"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def cmd(args, **kwargs):
    return subprocess.run(args, check=True, creationflags=HIDDEN, **kwargs)


def restrict(path):
    """Owner-only ACL (Windows): inheritance removed; the workspace account gets full control, plus the
    account that runs MySQL and the API when it differs (``MASARA_SERVICE_ACCOUNT``, e.g. HOST\\svc-masara).
    Broad principals such as Authenticated Users and Users lose access."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(path, 0o700)
        return
    principals = [subprocess.check_output(["whoami"], text=True).strip()]
    if os.environ.get("MASARA_SERVICE_ACCOUNT"):
        principals.append(os.environ["MASARA_SERVICE_ACCOUNT"])
    grants = [arg for p in principals for arg in ("/grant:r", p + ":(OI)(CI)F")]
    # Explicit ACL on the folder only; everything inside inherits it (a recursive grant would leave
    # files that only had inherited entries with an empty ACL).
    done = subprocess.run(["icacls", str(path), "/inheritance:r", *grants, "/C", "/Q"], capture_output=True, creationflags=HIDDEN)
    if done.returncode:
        # Typically the folder belongs to another account (e.g. the one running MySQL). Never fatal:
        # run `scripts/local.py harden` as that account or an administrator.
        print(f"warning: could not restrict {path.name}; run 'scripts/local.py harden' as its owner or an administrator")
        return False
    if any(path.iterdir()):
        subprocess.run(["icacls", str(path / "*"), "/reset", "/T", "/C", "/Q"], capture_output=True, check=False, creationflags=HIDDEN)
    return True


def harden():
    """Apply the owner-only ACL to every private local folder (safe to repeat)."""
    for folder in (PRIVATE, DATA, LOCAL / "documents", LOCAL / "backups"):
        if restrict(folder):
            print("restricted", folder.relative_to(ROOT))


def prepare():
    for folder in (PRIVATE, DATA, LOCAL / "documents", LOCAL / "backups"):
        restrict(folder)
    config = PRIVATE / "config.json"
    if not config.exists():
        names = ["root", "signing"] + [
            role + "_" + env
            for role in ("runtime", "migration")
            for env in ("development", "test")
        ]
        config.write_text(json.dumps({n: secrets.token_hex(32) for n in names}))
    if not (PRIVATE / "cert.pem").exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name(
            [x509.NameAttribute(NameOID.COMMON_NAME, "Masara local development")]
        )
        today = dt.datetime.now(dt.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(today - dt.timedelta(minutes=2))
            .not_valid_after(today + dt.timedelta(days=365))
            .add_extension(
                x509.SubjectAlternativeName(
                    [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
                ),
                False,
            )
            .sign(key, hashes.SHA256())
        )
        (PRIVATE / "key.pem").write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        (PRIVATE / "cert.pem").write_bytes(
            cert.public_bytes(serialization.Encoding.PEM)
        )
    return json.loads(config.read_text())


def db_connect(config):
    conn = pymysql.connect(
        host="127.0.0.1",
        port=33317,
        user="root",
        password=config["root"],
        autocommit=True,
        connect_timeout=2,
    )
    with conn.cursor() as c:
        c.execute("SELECT @@datadir")
        if Path(c.fetchone()[0]).resolve() != DATA.resolve():
            conn.close()
            raise RuntimeError("Unexpected database instance")
    return conn


def find_mysqld():
    """MASARA_MYSQLD, then PATH, then the usual Windows, Homebrew and Oracle installer locations."""
    if os.getenv("MASARA_MYSQLD"):
        return os.environ["MASARA_MYSQLD"]
    found = shutil.which("mysqld")
    if found:
        return found
    fallback = r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqld.exe"
    for path in (
        "/opt/homebrew/opt/mysql@8.0/bin/mysqld",  # Apple silicon Homebrew (keg-only)
        "/usr/local/opt/mysql@8.0/bin/mysqld",  # Intel Homebrew (keg-only)
        "/usr/local/mysql/bin/mysqld",  # Oracle macOS installer
        "/usr/sbin/mysqld",
        fallback,
    ):
        if Path(path).exists():
            return path
    return fallback


def ensure_mysql(config):
    if socket.socket().connect_ex(("127.0.0.1", 33317)) == 0:
        return db_connect(config)
    exe = find_mysqld()
    base = [exe, "--no-defaults", "--datadir=" + str(DATA)]
    if not (DATA / "mysql").is_dir():
        cmd(base + ["--initialize-insecure"])
    init = PRIVATE / "bootstrap.sql"
    init.write_text(
        "ALTER USER 'root'@'localhost' IDENTIFIED BY '" + config["root"] + "';"
    )
    with (LOCAL / "mysql.log").open("ab") as log:
        proc = subprocess.Popen(
            base
            + [
                "--port=33317",
                "--bind-address=127.0.0.1",
                "--mysqlx=OFF",
                "--init-file=" + str(init),
                "--console",
            ],
            stdout=log,
            stderr=log,
            # Windows: no console window. Elsewhere: own session, so closing the terminal does not stop MySQL.
            **({"creationflags": HIDDEN} if os.name == "nt" else {"start_new_session": True}),
        )
    for _ in range(100):
        try:
            conn = db_connect(config)
            init.unlink()
            return conn
        except pymysql.MySQLError:
            if proc.poll() is not None:
                break
            time.sleep(0.3)
    raise RuntimeError("Dedicated MySQL failed to start. See .local/mysql.log")


def setup(config=None):
    config = config or prepare()
    with ensure_mysql(config) as conn, conn.cursor() as c:
        for env in ("development", "test"):
            runtime = "runtime_" + env
            runtime_path = PRIVATE / (env + "-runtime.json")
            if not runtime_path.exists():
                runtime_path.write_text(
                    json.dumps(
                        {runtime: config[runtime], "signing": secrets.token_hex(32)}
                    )
                )
            # Phase 7: a separate sign-in identity and the two-factor secret key.
            auth = "auth_" + env
            if auth not in config:
                config[auth] = secrets.token_hex(32)
                (PRIVATE / "config.json").write_text(json.dumps(config))
            profile = json.loads(runtime_path.read_text())
            if profile.get(auth) != config[auth] or "mfa_key" not in profile:
                profile[auth] = config[auth]
                profile.setdefault("mfa_key", secrets.token_hex(32))
                runtime_path.write_text(json.dumps(profile))
            schema = "masara_phase1_" + env
            c.execute(
                "CREATE DATABASE IF NOT EXISTS " + schema + " CHARACTER SET utf8mb4"
            )
            for role in ("runtime", "migration", "auth"):
                user = role + "_" + env
                c.execute(
                    "CREATE USER IF NOT EXISTS %s@'localhost' IDENTIFIED BY %s",
                    (user, config[user]),
                )
                if role == "migration":
                    c.execute(
                        "GRANT ALL ON " + schema + ".* TO %s@'localhost'", (user,)
                    )
            isolated = dict(os.environ, MASARA_ENV=env)
            # Phase 4 installs immutability triggers. With binary logging on, MySQL
            # requires this flag before a non-SUPER migration account can create them.
            # It applies only to this dedicated workspace instance and resets on restart.
            c.execute("SET GLOBAL log_bin_trust_function_creators = 1")
            cmd([sys.executable, "-m", "alembic", "upgrade", "head"], env=isolated)
            # Least privilege is re-derived from scratch on every run, so obsolete grants disappear.
            for account in ("runtime_" + env, "auth_" + env):
                c.execute("REVOKE ALL PRIVILEGES, GRANT OPTION FROM %s@'localhost'", (account,))
            c.execute(
                f"GRANT SELECT (id, email, name, founder, admin, active, title, password_initial, mfa_enabled, activated_at) "
                f"ON {schema}.users TO %s@'localhost'",
                ("runtime_" + env,),
            )
            for table, priv in {
                "users": "SELECT",
                "finance_seat": "SELECT",
                "sessions": "SELECT,INSERT,UPDATE,DELETE",
                "login_buckets": "SELECT,INSERT,UPDATE,DELETE",
                "audit_events": "INSERT",
                # Read-only: lets recovery apply the password policy to the code's own account.
                "identity_tokens": "SELECT",
            }.items():
                c.execute(f"GRANT {priv} ON {schema}.{table} TO %s@'localhost'", ("auth_" + env,))
            c.execute(
                f"GRANT UPDATE (mfa_secret, mfa_pending, mfa_enabled, mfa_last_step, mfa_recovery) ON {schema}.users TO %s@'localhost'",
                ("auth_" + env,),
            )
            for routine in ("redeem_reset", "change_password", "touch_session"):
                c.execute(f"GRANT EXECUTE ON PROCEDURE {schema}.{routine} TO %s@'localhost'", ("auth_" + env,))
            for table, priv in {
                "finance_seat": "SELECT",
                "demo_metrics": "SELECT",
                "sessions": "SELECT",
                "login_buckets": "SELECT,INSERT,UPDATE,DELETE",
                "audit_events": "INSERT",
                "crm_lock": "SELECT,UPDATE",
                "crm_commands": "SELECT,INSERT",
                "crm_events": "SELECT,INSERT",
                "crm_files": "SELECT,INSERT",
                **{
                    table: "SELECT,INSERT,UPDATE"
                    for table in (
                        "leads",
                        "parties",
                        "contacts",
                        "enquiries",
                        "meetings",
                        "followups",
                        # Phase 3. Projects, milestones and tasks are archived, never deleted.
                        "projects",
                        "milestones",
                        "tasks",
                        "daily_updates",
                    )
                },
                # Membership can be withdrawn and a founder may remove their own time entry.
                "project_members": "SELECT,INSERT,UPDATE,DELETE",
                "time_entries": "SELECT,INSERT,DELETE",
                # Comments, project history and files are append-only.
                "task_comments": "SELECT,INSERT",
                "project_events": "SELECT,INSERT",
                "project_files": "SELECT,INSERT",
                # Phase 4 finance. Journals are written only by post_entry; posted
                # events, settlements, bank lines and files are append-only.
                "finance_lock": "SELECT,UPDATE",
                "number_series": "SELECT,INSERT,UPDATE",
                "accounts": "SELECT,INSERT,UPDATE",
                "periods": "SELECT,INSERT",
                "counterparties": "SELECT,INSERT,UPDATE",
                "expense_categories": "SELECT,INSERT,UPDATE",
                "subscriptions": "SELECT,INSERT,UPDATE",
                "renewal_reminders": "SELECT,INSERT",
                "expense_requests": "SELECT,INSERT,UPDATE",
                "request_events": "SELECT,INSERT",
                "finance_events": "SELECT,INSERT",
                "posting_lines": "SELECT,INSERT",
                "journal_entries": "SELECT",
                "journal_lines": "SELECT",
                "settlements": "SELECT,INSERT",
                "prepaid_schedules": "SELECT,INSERT",
                "bank_statements": "SELECT,INSERT,UPDATE",
                "bank_lines": "SELECT,INSERT",
                "recon_matches": "SELECT,INSERT,UPDATE",
                "recon_members": "SELECT,INSERT,UPDATE",
                "finance_files": "SELECT,INSERT",
                # Phase 5 billing. Issued documents are frozen by triggers; history is append-only.
                "company_profile": "SELECT,UPDATE",
                "documents": "SELECT,INSERT,UPDATE",
                "document_lines": "SELECT,INSERT,UPDATE,DELETE",
                "payments": "SELECT,INSERT",
                "payment_allocations": "SELECT,INSERT",
                "document_events": "SELECT,INSERT",
                "advance_history_issues": "SELECT",
                "opening_reviews": "SELECT,INSERT",
                "report_snapshots": "SELECT,INSERT",
            }.items():
                c.execute(
                    f"GRANT {priv} ON {schema}.{table} TO %s@'localhost'",
                    ("runtime_" + env,),
                )
            for routine in ("touch_session", "post_entry", "close_period"):
                c.execute(
                    f"GRANT EXECUTE ON PROCEDURE {schema}.{routine} TO %s@'localhost'",
                    ("runtime_" + env,),
                )
            cmd([sys.executable, "-m", "backend.seed"], env=isolated)
            cmd([sys.executable, "-m", "backend.crm_seed"], env=isolated)


if __name__ == "__main__":
    if sys.argv[1:] == ["stop-db"]:
        config = json.loads((PRIVATE / "config.json").read_text())
        with db_connect(config) as conn, conn.cursor() as c:
            c.execute("SHUTDOWN")
    elif sys.argv[1:] == ["harden"]:
        harden()
    elif sys.argv[1:] == ["migrate"]:
        # Upgrade schemas and refresh grants without re-applying the private-folder ACL
        # (use when the folder's permissions are already managed by the workspace owner).
        setup(json.loads((PRIVATE / "config.json").read_text()))
    else:
        setup()
