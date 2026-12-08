"""Phase 2 completion: metric accuracy, stage history, follow-up views,
activity exports, duplicate client hints, schema and access boundaries."""

import csv
import io
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import inspect, text, update
from backend.config import ORIGIN, PREFIX
from backend.crm import today
from backend.schema import users
from test_crm import workspace  # noqa: F401  (shared fixture)

C = PREFIX + "/crm/"


@pytest.mark.parametrize("route", ["activity", "activity.csv", "clients.csv"])
def test_new_routes_private(client, route):
    assert client.get(C + route).status_code == 401


def test_schema_0004(admin_db):
    with admin_db.connect() as c:
        cols = {x["name"] for x in inspect(c).get_columns("leads")}
        assert {"stage_changed_at", "won_at", "lost_at"} <= cols
        assert "website" in {x["name"] for x in inspect(c).get_columns("parties")}
        names = {i["name"] for i in inspect(c).get_indexes("followups")}
        assert "ix_followups_owner_done_due" in names
        assert not c.scalar(
            text("SELECT COUNT(*) FROM leads WHERE stage_changed_at IS NULL")
        )
        assert not c.scalar(
            text("SELECT COUNT(*) FROM leads WHERE stage='Won' AND won_at IS NULL")
        )


def test_metrics_match_records(workspace):  # noqa: F811
    c, w, _ = workspace
    before = c.get(C + "overview?days=7").json()
    assert before["period"]["days"] == 7 and before["period"]["end"] == str(today())
    ids = [
        w("leads", {"name": f"Metric fixture {n}", "value": v, "source": "Metric test"})
        .json()["id"]
        for n, v in enumerate(["1000.10", "2000.20", None])
    ]
    after = c.get(C + "overview?days=7").json()
    assert after["new"] == before["new"] + 3
    assert after["cohort"] == before["cohort"] + 3
    assert after["missing_estimates"] == before["missing_estimates"] + 1
    assert Decimal(after["pipeline_value"]) - Decimal(before["pipeline_value"]) == Decimal(
        "3000.30"
    )
    # Stage totals equal the sum of their stage values.
    assert Decimal(after["pipeline_value"]) == sum(
        Decimal(p["value"]) for p in after["pipeline"] if p["stage"] not in ("Won", "Lost")
    )
    assert after["total"] == sum(p["count"] for p in after["pipeline"])
    # Win one, lose one.
    assert w(f"leads/{ids[0]}/convert", {"version": 1}).status_code == 200
    assert (
        w(
            f"leads/{ids[1]}",
            {"version": 1, "stage": "Lost", "lost_reason": "Budget withdrawn"},
            "PATCH",
        ).status_code
        == 200
    )
    final = c.get(C + "overview?days=7").json()
    assert final["won_period"] == after["won_period"] + 1
    assert final["lost_period"] == after["lost_period"] + 1
    assert Decimal(final["won_value_period"]) - Decimal(
        after["won_value_period"]
    ) == Decimal("1000.10")
    assert final["cohort_won"] == after["cohort_won"] + 1
    assert final["conversion"] == round(final["cohort_won"] * 100 / final["cohort"], 1)
    assert Decimal(final["pipeline_value"]) == Decimal(after["pipeline_value"]) - Decimal(
        "3000.30"
    )
    assert any(r["name"] == "Budget withdrawn" for r in final["lost_reasons"])
    # Estimated pipeline is never reported as revenue on the dashboard. An open estimate of its own
    # keeps the pipeline non-zero, so the check also holds on a freshly initialized (empty) schema.
    w("leads", {"name": "Metric fixture open", "value": "750.00", "source": "Metric test"})
    current = c.get(C + "overview?days=7").json()
    assert Decimal(current["pipeline_value"]) > 0
    dash = c.get(PREFIX + "/dashboard?days=7").json()
    assert dash["demo"] is False and dash["revenue"] != current["pipeline_value"]
    assert dash["crm"]["pipeline_value"] == current["pipeline_value"]
    # Stage history is structured and ordered.
    timeline = c.get(C + f"leads/{ids[1]}").json()["timeline"]
    stage = [e for e in timeline if e["kind"] == "stage.changed"][0]
    assert stage["changes"] == {"from": "New", "to": "Lost", "reason": "Budget withdrawn"}
    assert c.get(C + f"leads/{ids[1]}").json()["lost_at"]


def test_personal_and_company_followups(workspace):  # noqa: F811
    c, w, _ = workspace
    me = c.get(PREFIX + "/me").json()["id"]
    lead = w("leads", {"name": "Follow-up fixture"}).json()["id"]
    before = c.get(C + "overview").json()
    overdue = w(
        "followups",
        {
            "lead_id": lead,
            "subject": "Send overdue pack",
            "due": str(today() - timedelta(days=2)),
        },
    ).json()["id"]
    w(
        "followups",
        {"lead_id": lead, "subject": "Peer call", "due": str(today()), "owner_id": 4},
    )
    after = c.get(C + "overview").json()
    assert after["my_overdue"] == before["my_overdue"] + 1
    assert after["overdue"] == before["overdue"] + 1
    assert after["upcoming"] == before["upcoming"] + 1
    assert after["my_upcoming"] == before["my_upcoming"]
    mine = c.get(C + f"followups?owner_id={me}&state=overdue&size=100").json()
    row = next(r for r in mine["items"] if r["id"] == overdue)
    assert row["lead_name"] == "Follow-up fixture" and row["owner"]
    assert mine["total"] == len(mine["items"])
    w(f"followups/{overdue}", {"done": True}, "PATCH")
    assert c.get(C + "overview").json()["my_overdue"] == before["my_overdue"]


def test_activity_and_client_exports(workspace):  # noqa: F811
    c, w, _ = workspace
    party = w("clients", {"name": "@Formula Client", "website": "formula.example"}).json()[
        "id"
    ]
    w("communications", {"client_id": party, "summary": "=HYPERLINK(1)"})
    page = c.get(C + "activity?size=5").json()
    assert page["items"][0]["client_name"] == "@Formula Client"
    assert page["items"][0]["actor_name"]
    rows = list(
        csv.reader(io.StringIO(c.get(C + "activity.csv").content.decode("utf-8-sig")))
    )
    assert rows[0][:3] == ["Time (UTC)", "Activity", "Summary"]
    assert any(r[2] == "'=HYPERLINK(1)" and r[4] == "'@Formula Client" for r in rows)
    clients = list(
        csv.reader(io.StringIO(c.get(C + "clients.csv").content.decode("utf-8-sig")))
    )
    assert ["'@Formula Client", "Company", "Active", "", "", "https://formula.example", ""] in clients


def test_duplicate_client_hint_and_contact_title(workspace):  # noqa: F811
    c, w, _ = workspace
    party = w(
        "clients", {"name": "Hint Holdings", "email": "ops@hint.example"}
    ).json()["id"]
    hint = c.get(C + "duplicates", params={"email": "OPS@hint.example"}).json()
    assert party in {r["id"] for r in hint["clients"]}
    assert (
        w(
            f"clients/{party}/contacts",
            {"name": "Rania", "title": "Operations lead"},
        ).status_code
        == 200
    )
    assert c.get(C + f"clients/{party}").json()["contacts"][0]["title"] == "Operations lead"
    assert w("clients", {"name": "Bad site", "website": "not a site"}).status_code == 422


def test_conversion_keeps_post_sale_followups(workspace):  # noqa: F811
    c, w, _ = workspace
    me = c.get(PREFIX + "/me").json()["name"]
    lead = w("leads", {"name": "Post-sale fixture", "next_followup": str(today())}).json()["id"]
    w("followups", {"lead_id": lead, "subject": "Agree pilot dates", "due": str(today())})
    assert w(f"leads/{lead}/convert", {"version": 1}).status_code == 200
    profile = c.get(C + f"leads/{lead}").json()
    state = {r["subject"]: r["done"] for r in profile["followups"]}
    # The automatic sales chase ends; the founder's own task survives the win.
    assert state == {"Lead follow-up": True, "Agree pilot dates": False}
    assert {r["actor_name"] for r in profile["timeline"]} == {me}


def test_stale_stage_move_is_rejected(workspace):  # noqa: F811
    c, w, _ = workspace
    lead = w("leads", {"name": "Concurrent stage fixture"}).json()["id"]
    first = w(f"leads/{lead}", {"version": 1, "stage": "Contacted"}, "PATCH")
    second = w(f"leads/{lead}", {"version": 1, "stage": "Qualified"}, "PATCH")
    assert (first.status_code, second.status_code) == (200, 409)
    assert c.get(C + f"leads/{lead}").json()["stage"] == "Contacted"
    # The returned version lets a client chain a second move without reloading.
    assert first.json()["version"] == 2
    # Won is reachable only through conversion.
    assert w(f"leads/{lead}", {"version": 2, "stage": "Won"}, "PATCH").status_code == 422


def test_crm_writes_grant_no_finance_authority(workspace, accounts):  # noqa: F811
    c, w, h = workspace
    me = c.get(PREFIX + "/me").json()
    assert me["admin"] and not me["canWriteFinance"]
    probe = {"date": "2026-11-01", "description": "Authority probe", "lines": [{"account_id": 999999, "side": "debit", "amount": "1.00"}, {"account_id": 999998, "side": "credit", "amount": "1.00"}]}
    assert c.post(PREFIX + "/finance/transactions/journal", json=probe, headers=h).status_code == 403


def test_file_download_requires_session(workspace, client):  # noqa: F811
    c, w, h = workspace
    lead = w("leads", {"name": "File fixture"}).json()["id"]
    up = c.post(
        C + "files",
        params={"lead_id": lead},
        content=b"private",
        headers={**h, "Idempotency-Key": str(uuid4()), "X-Filename": "note.txt"},
    )
    assert up.status_code == 200
    bad = c.post(
        C + "files",
        params={"lead_id": lead},
        content=b"MZ\x90\x00",
        headers={**h, "Idempotency-Key": str(uuid4()), "X-Filename": "tool.exe"},
    )
    assert bad.status_code == 422
    fid = up.json()["id"]
    c.cookies.clear()
    assert c.get(C + f"files/{fid}").status_code == 401


def test_non_founder_denied_new_routes(workspace, admin_db):  # noqa: F811
    c, _, _ = workspace
    with admin_db.begin() as db:
        db.execute(update(users).where(users.c.id == 2).values(founder=False))
    try:
        for route in ("activity", "activity.csv", "clients.csv", "overview?days=90"):
            assert c.get(C + route).status_code == 403
    finally:
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.id == 2).values(founder=True))
    assert ORIGIN
