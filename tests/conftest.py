import os

os.environ["MASARA_ENV"] = "test"
import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from backend.config import db_url, LOCAL, ORIGIN
from backend.main import app
from backend.schema import limits, sessions


@pytest.fixture
def admin_db():
    engine = create_engine(db_url(True))
    with engine.begin() as connection:
        connection.execute(delete(limits))
        connection.execute(delete(sessions))
    yield engine
    engine.dispose()


@pytest.fixture
def client(admin_db):
    with TestClient(app, base_url=ORIGIN) as c:
        yield c


@pytest.fixture
def accounts():
    return json.loads((LOCAL / "private/test-founders.json").read_text())


def sign_in(c, account, **extra):
    token = c.get("/api/erp/v1/auth/challenge").json()["csrf"]
    return c.post(
        "/api/erp/v1/auth/login",
        json={"email": account["email"], "password": account["password"], **extra},
        headers={"origin": ORIGIN, "x-csrf-token": token},
    )
