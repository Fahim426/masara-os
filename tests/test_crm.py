from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from datetime import timedelta
import csv, io
import pytest
from sqlalchemy import select, update, func
from backend.config import ORIGIN, PREFIX, db_url
from backend.schema import users
from backend.crm import today
from migrations.crm_v3 import tables
from conftest import sign_in

C = PREFIX + "/crm/"


@pytest.fixture
def workspace(client, accounts, admin_db):
    assert db_url().database == "masara_phase1_test"
    with admin_db.begin() as db:
        last = {t.name: db.scalar(select(func.max(t.c.id))) or 0 for t in tables}
    sign_in(client, accounts[1])
    h = {"origin": ORIGIN, "X-CSRF-Token": client.get(PREFIX + "/me").json()["csrf"]}

    def write(path, body, method="POST", key=None):
        return client.request(
            method,
            C + path,
            json=body,
            headers={**h, "Idempotency-Key": key or str(uuid4())},
        )

    yield client, write, h
    with admin_db.begin() as db:
        for t in reversed(tables):
            db.execute(t.delete().where(t.c.id > last[t.name]))


@pytest.mark.parametrize(
    "route",
    [
        "overview",
        "clients",
        "leads",
        "followups",
        "leads.csv",
        "search?q=Atlas",
        "files/1",
    ],
)
def test_crm_private(client, route):
    assert client.get(C + route).status_code == 401


def test_duplicate_and_concurrent_create(workspace):
    c, write, h = workspace
    body = {
        "name": "Maple Example",
        "email": "Review@Example.TEST",
        "phone": "+971 (50) 123-4567",
        "website": "https://www.example.test/a",
    }
    key = str(uuid4())
    with ThreadPoolExecutor(2) as pool:
        result = list(pool.map(lambda _: write("leads", body, key=key), range(2)))
    assert all(r.status_code == 200 for r in result)
    assert result[0].json() == result[1].json()
    assert write("leads", {**body, "name": "Other"}, key=key).status_code == 409
    for field, value in [
        ("name", "Maple   Example"),
        ("phone", "00971501234567"),
        ("email", "review@example.test"),
        ("website", "example.test/b"),
    ]:
        assert c.get(C + "duplicates", params={field: value}).json()["items"]
    with ThreadPoolExecutor(2) as pool:
        result = list(
            pool.map(lambda _: write("leads", {"name": "Parallel Partners"}), range(2))
        )
    assert sorted(r.status_code for r in result) == [200, 409]
    assert write("leads", body).status_code == 409
    r = write("leads", {**body, "duplicate_reason": "Separate support contract"})
    assert r.status_code == 200
    assert any(
        e["kind"] == "duplicate.override"
        for e in c.get(C + "leads/" + str(r.json()["id"])).json()["timeline"]
    )


def test_workflow_and_metrics(workspace):
    c, w, h = workspace
    before = c.get(C + "overview").json()
    lead = w(
        "leads", dict(name="Fixture Laboratory", value="1250.80", contact="Dana")
    ).json()["id"]
    p = f"leads/{lead}"
    assert (
        w(p, dict(version=1, owner_id=3, stage="Discussion"), "PATCH").status_code
        == 200
    )
    assert w(p, dict(version=1, stage="Qualified"), "PATCH").status_code == 409
    assert w(p, dict(version=2, stage="Lost"), "PATCH").status_code == 422
    assert (
        w(
            "enquiries",
            dict(lead_id=lead, requirement="Intake automation", budget="1000"),
        ).status_code
        == 200
    )
    assert (
        w(
            "meetings",
            dict(
                lead_id=lead,
                at="2026-12-01T09:00:00+04:00",
                summary="Discovery",
                participants="Dana",
                actions="Send scope",
                deadline=today().isoformat(),
            ),
        ).status_code
        == 200
    )
    assert (
        w("communications", dict(lead_id=lead, summary="Client called")).status_code
        == 200
    )
    attachment = c.post(
        C + "files",
        params={"lead_id": lead},
        content=b"Meeting record",
        headers={**h, "Idempotency-Key": str(uuid4()), "X-Filename": "brief.txt"},
    )
    assert attachment.status_code == 200
    assert (
        c.get(C + "files/" + str(attachment.json()["id"])).content == b"Meeting record"
    )
    current = c.get(C + "overview").json()
    from decimal import Decimal

    assert Decimal(current["pipeline_value"]) - Decimal(
        before["pipeline_value"]
    ) == Decimal("1250.80")
    assert current["my_upcoming"] == before["my_upcoming"] + 1
    assert c.get(PREFIX + "/dashboard").json()["crm"]["active"] == before["active"] + 1
    invoice_check = c.post(
        PREFIX + "/finance/transactions/journal",
        json={"date": "2026-11-01", "description": "Authority probe", "lines": [{"account_id": 999999, "side": "debit", "amount": "1.00"}, {"account_id": 999998, "side": "credit", "amount": "1.00"}]},
        headers={**h, "Idempotency-Key": str(uuid4())},
    )
    assert invoice_check.status_code == 403
    key = str(uuid4())
    won = w(p + "/convert", {"version": 2}, key=key)
    assert (
        won.status_code == 200
        and won.json() == w(p + "/convert", {"version": 2}, key=key).json()
    )
    party = c.get(C + "clients/" + str(won.json()["client_id"])).json()
    assert party["contacts"][0]["primary"] and party["leads"][0]["stage"] == "Won"
    assert party["meetings"][0]["at"].startswith("2026-12-01T05:00")
    assert len(party["enquiries"]) == len(party["files"]) == 1
    assert {
        "owner.changed",
        "stage.changed",
        "communication.logged",
        "lead.converted",
        "enquiry.created",
        "meeting.recorded",
        "file.attached",
    } <= set(e["kind"] for e in party["timeline"])
    assert w(p, dict(version=3, stage="New"), "PATCH").status_code == 409
    after = c.get(C + "overview").json()
    assert (
        after["won"] == before["won"] + 1
        and after["pipeline_value"] == before["pipeline_value"]
    )
    assert after["conversion"] == round(after["won"] * 100 / after["total"], 1)


def test_existing_client_and_reminders(workspace):
    c, w, _ = workspace
    party = w("clients", {"name": "Fixture Company"}).json()["id"]
    lead = w("leads", {"name": "Fixture opportunity"}).json()["id"]
    payload = {
        "client_id": party,
        "lead_id": lead,
        "subject": "Call",
        "due": today().isoformat(),
    }
    assert w("followups", payload).status_code == 422
    assert (
        w(f"leads/{lead}", {"version": 1, "client_id": party}, "PATCH").status_code
        == 200
    )
    r = w(
        "followups",
        {**payload, "due": (today() - timedelta(days=1)).isoformat(), "owner_id": 2},
    ).json()
    assert r["id"] in {
        x["id"]
        for x in c.get(C + "followups?owner_id=2&state=overdue&size=100").json()[
            "items"
        ]
    }
    assert w(f"followups/{r['id']}", {"done": True}, "PATCH").status_code == 200
    assert (
        w(f"leads/{lead}/convert", {"version": 2, "client_id": party}).json()[
            "client_id"
        ]
        == party
    )
    for name in ["Contact A", "Contact B"]:
        assert (
            w(f"clients/{party}/contacts", {"name": name, "primary": True}).status_code
            == 200
        )
    assert (
        sum(r["primary"] for r in c.get(C + f"clients/{party}").json()["contacts"]) == 1
    )


def test_archive_filter_export(workspace):
    c, w, h = workspace
    lead = w(
        "leads", {"name": "=Fixture Excel", "source": "CRM test", "priority": "High"}
    ).json()["id"]
    result = c.get(C + "leads.csv?source=CRM%20test")
    records = list(csv.reader(io.StringIO(result.content.decode("utf-8-sig"))))
    assert len(records) == 2 and records[1][1] == "'=Fixture Excel"
    assert (
        c.get(C + "leads?priority=High&source=CRM%20test&page=1&size=1").json()["total"]
        == 1
    )
    assert (
        w(f"leads/{lead}", {"version": 1, "archived": True}, "PATCH").status_code == 200
    )
    assert c.get(C + "leads?archived=true&source=CRM%20test").json()["total"] == 1
    assert not c.get(C + "search?q=Fixture%20Excel").json()["items"]
    assert (
        w(f"leads/{lead}", {"version": 2, "name": "Change"}, "PATCH").status_code == 409
    )


def test_employee_admin_and_csrf(workspace, admin_db):
    c, w, h = workspace
    assert c.post(C + "leads", json={"name": "blocked"}).status_code == 403
    with admin_db.begin() as db:
        db.execute(update(users).where(users.c.id == 2).values(founder=False))
    try:
        assert c.get(C + "overview").status_code == 403
        assert c.get(C + "leads.csv").status_code == 403
        assert w("leads", {"name": "blocked"}).status_code == 403
    finally:
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.id == 2).values(founder=True))


def test_enquiry_files_linking_and_revision(workspace):
    c, w, h = workspace
    party = w("clients", {"name": "Cypress test"}).json()["id"]
    enquiry = w("enquiries", {"requirement": "Scope a pilot"}).json()["id"]
    ep = f"enquiries/{enquiry}"
    upload = c.post(
        C + "files",
        params={"enquiry_id": enquiry},
        content=b"Scope record",
        headers={**h, "Idempotency-Key": str(uuid4()), "X-Filename": "scope.txt"},
    )
    assert upload.status_code == 200
    old = c.get(C + ep).json()
    body = {
        "requirement": "Scope a pilot",
        "client_id": party,
        "owner_id": 2,
        "status": "In progress",
        "followup_date": today().isoformat(),
    }
    assert (
        c.patch(
            C + ep, json=body, headers={**h, "If-Match": old["revision"]}
        ).status_code
        == 200
    )
    assert (
        c.patch(
            C + ep, json=body, headers={**h, "If-Match": old["revision"]}
        ).status_code
        == 409
    )
    profile = c.get(C + f"clients/{party}").json()
    assert profile["files"][0]["name"] == "scope.txt"
    assert {r["kind"] for r in profile["timeline"]} >= {
        "enquiry.created",
        "enquiry.updated",
        "file.attached",
    }
    assert profile["followups"][0]["owner_id"] == 2
    body.update(status="Closed")
    assert (
        c.patch(
            C + ep,
            json=body,
            headers={**h, "If-Match": c.get(C + ep).json()["revision"]},
        ).status_code
        == 200
    )
    assert c.get(C + f"clients/{party}").json()["followups"][0]["done"]


def test_meeting_note_and_contact_search(workspace):
    c, w, h = workspace
    party = w("clients", {"name": "Station test"}).json()["id"]
    assert (
        w(
            f"clients/{party}/contacts",
            {"name": "Eli Example", "phone": "+971501234569"},
        ).status_code
        == 200
    )
    assert (
        c.get(C + "search", params={"q": "Eli Example"}).json()["items"][0]["id"]
        == party
    )
    assert (
        c.get(C + "clients", params={"q": "+971 50 1234569"}).json()["items"][0]["id"]
        == party
    )
    body = {
        "client_id": party,
        "summary": "Scheduled",
        "at": "2026-12-04T11:00:00+04:00",
    }
    uid = w("meetings", body).json()["id"]
    mp = C + f"meetings/{uid}"
    hdr = {**h, "If-Match": c.get(mp).json()["revision"]}
    body.update(
        summary="Reviewed pilot",
        decisions="Proceed",
        actions="Send plan",
        deadline=today().isoformat(),
    )
    assert c.patch(mp, json=body, headers=hdr).status_code == 200
    assert c.patch(mp, json=body, headers=hdr).status_code == 409
    profile = c.get(C + f"clients/{party}").json()
    assert profile["meetings"][0]["decisions"] == "Proceed"
    assert profile["followups"][0]["subject"] == "Send plan"
