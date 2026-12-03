"""Phase 3: projects, tasks, daily updates, time and team reporting."""

import csv
import io
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import func, inspect, select, text, update
from backend.config import ORIGIN, PREFIX
from backend.crm import today
from backend.schema import users
from migrations.projects_v5 import tables as project_tables
from migrations.runtime_v5 import meetings, time_entries
from test_crm import workspace  # noqa: F401  (shared fixture)

P = PREFIX + "/projects"
C = PREFIX + "/crm/"


@pytest.fixture
def team(workspace, admin_db):  # noqa: F811
    """Project tables are cleaned before the CRM fixture removes clients and leads."""
    with admin_db.begin() as db:
        last = {t.name: db.scalar(select(func.max(t.c.id))) or 0 for t in project_tables}
    c, w, h = workspace

    def pw(path, body, method="POST", key=None):
        return c.request(
            method,
            P + path,
            json=body,
            headers={**h, "Idempotency-Key": key or str(uuid4())},
        )

    yield c, w, pw, h
    with admin_db.begin() as db:
        db.execute(
            update(meetings)
            .where(meetings.c.project_id > last["projects"])
            .values(project_id=None)
        )
        for t in reversed(project_tables):
            if t.name == "tasks":  # subtasks reference their parent task
                db.execute(t.delete().where(t.c.id > last[t.name], t.c.parent_id.is_not(None)))
            db.execute(t.delete().where(t.c.id > last[t.name]))


def client_with_opportunity(w, name="Delivery client"):
    lead = w("leads", {"name": name + " " + uuid4().hex[:6]}).json()["id"]
    won = w(f"leads/{lead}/convert", {"version": 1}).json()
    return won["client_id"], lead


def new_project(pw, client_id, **extra):
    body = {"name": "Rollout " + uuid4().hex[:6], "client_id": client_id, **extra}
    r = pw("", body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.mark.parametrize(
    "route",
    ["", "/overview", "/tasks", "/updates", "/reports/weekly", "/activity", "/projects.csv"],
)
def test_project_routes_are_private(client, route):
    assert client.get(P + route).status_code == 401


def test_schema_0005(admin_db):
    with admin_db.connect() as db:
        # 0005 is applied (later revisions build on it).
        assert db.execute(text("SELECT version_num FROM alembic_version")).scalar() >= "0005"
    names = set(inspect(admin_db).get_table_names())
    assert {t.name for t in project_tables} <= names
    assert "project_id" in {c["name"] for c in inspect(admin_db).get_columns("meetings")}


def test_client_to_team_report_workflow(team):
    """CRM client → project → team → milestones → tasks → update → complete → report."""
    c, w, pw, _ = team
    me = c.get(PREFIX + "/me").json()["id"]
    client_id, lead_id = client_with_opportunity(w)
    pid = new_project(
        pw, client_id, lead_id=lead_id, member_ids=[3, 4], status="Active",
        budget="12000.00", estimated_hours="40", due_date=str(today() + timedelta(days=30)),
    )
    p = c.get(P + f"/{pid}").json()
    assert p["ref"] == f"PR-{pid:06d}" and p["lead_ref"] == f"LD-{lead_id:06d}"
    assert {m["user_id"] for m in p["members"]} == {me, 3, 4}
    assert (p["progress"], p["health"], p["owner_id"]) == (0, "On track", me)
    # Milestones and tasks with assignment rules.
    m1 = pw(f"/{pid}/milestones", {"name": "Discovery", "due": str(today() + timedelta(days=7))}).json()["id"]
    pw(f"/{pid}/milestones", {"name": "Delivery"})
    t1 = pw("/tasks", {"project_id": pid, "title": "Map current process", "milestone_id": m1,
                       "assignee_id": me, "due": str(today()), "priority": "High"}).json()["id"]
    t2 = pw("/tasks", {"project_id": pid, "title": "Draft automation plan", "assignee_id": 3}).json()["id"]
    sub = pw("/tasks", {"project_id": pid, "title": "Interview finance", "parent_id": t1, "assignee_id": me}).json()["id"]
    assert pw("/tasks", {"project_id": pid, "title": "Too deep", "parent_id": sub}).status_code == 422
    assert pw("/tasks", {"project_id": pid, "title": "Outsider", "assignee_id": 1}).status_code == 422
    assert pw(f"/tasks/{t1}/comments", {"body": "Started with the AP team"}).status_code == 200
    detail = c.get(P + f"/tasks/{t1}").json()
    assert detail["subtasks"][0]["id"] == sub and detail["comments"][0]["author_name"]
    # Daily update in a single request, then optional time.
    assert c.put(P + f"/updates/{today()}", json={"completed": "Mapped AP flow", "tomorrow": "Draft plan",
                 "blockers": "Waiting for ERP export"}, headers=team[3]).status_code == 200
    assert pw("/time", {"project_id": pid, "task_id": t1, "day": str(today()), "minutes": 90}).status_code == 200
    # Completing work moves progress; a stale version is refused.
    assert pw(f"/tasks/{t1}", {"version": 1, "status": "Done"}, "PATCH").json()["version"] == 2
    assert pw(f"/tasks/{t1}", {"version": 1, "status": "Review"}, "PATCH").status_code == 409
    assert c.get(P + f"/{pid}").json()["progress"] == 33
    for t in (t2, sub):
        assert pw(f"/tasks/{t}", {"version": 1, "status": "Done"}, "PATCH").status_code == 200
    assert pw(f"/milestones/{m1}", {"done": True}, "PATCH").status_code == 200
    p = c.get(P + f"/{pid}").json()
    assert p["progress"] == 100 and p["hours_logged"] == 1.5
    assert p["profitability"]["effort_used"] == 4 and p["profitability"]["revenue"] == "0.00"
    # Team report for the week.
    week = c.get(P + "/reports/weekly").json()
    mine = next(x for x in week["people"] if x["user_id"] == me)
    assert mine["completed"] >= 2 and mine["hours"] >= 1.5 and mine["updates"] >= 1
    assert any("Waiting for ERP export" in b["text"] for b in mine["blockers"])
    row = next(x for x in week["projects"] if x["id"] == pid)
    assert (row["completed_week"], row["open"], row["progress"]) == (3, 0, 100)
    ov = c.get(P + "/overview").json()
    assert ov["my_update_today"] and any(x["id"] == pid for x in ov["projects"])
    # Close the project; the timeline records the whole story.
    assert pw(f"/{pid}", {"version": 1, "status": "Completed"}, "PATCH").status_code == 200
    kinds = {e["kind"] for e in c.get(P + f"/{pid}").json()["timeline"]}
    assert {"project.created", "team.set", "milestone.added", "task.created", "subtask.created",
            "task.commented", "time.logged", "task.completed", "milestone.completed",
            "status.changed"} <= kinds


def test_budget_is_never_revenue(team):
    c, w, pw, _ = team
    before = c.get(PREFIX + "/dashboard").json()
    client_id, _ = client_with_opportunity(w)
    new_project(pw, client_id, status="Active", budget="250000.00")
    after = c.get(PREFIX + "/dashboard").json()
    for k in ("revenue", "expenses", "profit", "outstanding"):
        assert after[k] == before[k]
    assert float(after["delivery"]["planned_budget"]) >= 250000
    assert after["delivery"]["active_projects"] == before["delivery"]["active_projects"] + 1


def test_internal_meeting_reuses_crm_record(team):
    c, w, pw, _ = team
    client_id, _ = client_with_opportunity(w)
    pid = new_project(pw, client_id)
    r = w("meetings", {"at": "2026-12-04T09:00:00+04:00", "summary": "Sprint planning",
                       "participants": "All founders", "project_id": pid})
    assert r.status_code == 200
    p = c.get(P + f"/{pid}").json()
    assert p["meetings"][0]["summary"] == "Sprint planning"
    assert any(e["kind"] == "meeting.recorded" for e in p["timeline"])
    assert w("meetings", {"at": "2026-12-04T09:00:00+04:00", "summary": "x", "project_id": 10**8}).status_code == 404


def test_team_membership_rules(team):
    c, w, pw, _ = team
    me = c.get(PREFIX + "/me").json()["id"]
    client_id, _ = client_with_opportunity(w)
    pid = new_project(pw, client_id, member_ids=[3])
    assert c.delete(P + f"/{pid}/members/{me}", headers=team[3]).status_code == 409
    pw("/tasks", {"project_id": pid, "title": "Owned by 3", "assignee_id": 3})
    assert c.delete(P + f"/{pid}/members/3", headers=team[3]).status_code == 409
    assert pw(f"/{pid}/members", {"user_id": 4}).status_code == 200
    assert pw(f"/{pid}/members", {"user_id": 4}).status_code == 409
    assert c.delete(P + f"/{pid}/members/4", headers=team[3]).status_code == 200
    # Lead and opportunity must belong to the selected client.
    other, other_lead = client_with_opportunity(w, "Other client")
    assert pw("", {"name": "Mismatch", "client_id": client_id, "lead_id": other_lead}).status_code == 422
    assert pw("", {"name": "Bad dates", "client_id": client_id, "start_date": "2026-12-10",
                   "due_date": "2026-12-01"}).status_code == 422


def test_daily_update_and_time_rules(team, admin_db):
    c, w, pw, h = team
    me = c.get(PREFIX + "/me").json()["id"]
    old = today() - timedelta(days=3)
    assert c.put(P + f"/updates/{old}", json={"completed": "x"}, headers=h).status_code == 422
    assert c.put(P + f"/updates/{today()}", json={"blockers": "only blockers"}, headers=h).status_code == 422
    # Upsert keeps one row per founder per day.
    for text_ in ("first", "revised"):
        assert c.put(P + f"/updates/{today()}", json={"completed": text_}, headers=h).status_code == 200
    day = c.get(P + "/updates").json()
    assert next(x for x in day["items"] if x["user_id"] == me)["completed"] == "revised"
    assert day["team"] == 4
    client_id, _ = client_with_opportunity(w)
    outsider = new_project(pw, client_id, owner_id=3)
    assert pw("/time", {"project_id": outsider, "day": str(today()), "minutes": 30}).status_code == 422
    pid = new_project(pw, client_id)
    future = str(today() + timedelta(days=1))
    assert pw("/time", {"project_id": pid, "day": future, "minutes": 30}).status_code == 422
    assert pw("/time", {"project_id": pid, "day": str(today()), "minutes": 0}).status_code == 422
    mine = pw("/time", {"project_id": pid, "day": str(today()), "minutes": 45}).json()["id"]
    with admin_db.begin() as db:
        theirs = db.execute(
            time_entries.insert().values(user_id=3, project_id=pid, day=today(), minutes=15,
                                         note="", created_at=func.now())
        ).inserted_primary_key[0]
    assert c.delete(P + f"/time/{theirs}", headers=h).status_code == 403
    assert c.delete(P + f"/time/{mine}", headers=h).status_code == 200
    assert all(e["id"] != mine for e in c.get(P + "/time").json()["items"])


def test_exports_neutralise_formulas(team):
    c, w, pw, _ = team
    client_id, _ = client_with_opportunity(w)
    pid = new_project(pw, client_id)
    pw(f"/{pid}", {"version": 1, "name": "=HYPERLINK(\"http://x\")"}, "PATCH")
    pw("/tasks", {"project_id": pid, "title": "+cmd|' /C calc'!A0"})
    for route, needle in (("/projects.csv", "'=HYPERLINK"), ("/tasks.csv", "'+cmd")):
        r = c.get(P + route)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert needle in r.text
        c_csv = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
        assert len(c_csv) >= 2
    weekly = c.get(P + "/reports/weekly.csv")
    assert weekly.status_code == 200 and "Weekly team report" in weekly.text


def test_idempotent_create_and_archive_locks_writes(team):
    c, w, pw, _ = team
    client_id, _ = client_with_opportunity(w)
    key = str(uuid4())
    body = {"name": "Once only", "client_id": client_id}
    first, again = pw("", body, key=key), pw("", body, key=key)
    assert first.json() == again.json()
    assert pw("", {**body, "name": "Different"}, key=key).status_code == 409
    pid = first.json()["id"]
    assert pw(f"/{pid}", {"version": 1, "archived": True}, "PATCH").status_code == 200
    assert pw("/tasks", {"project_id": pid, "title": "Blocked"}).status_code == 409
    assert pw(f"/{pid}", {"version": 2, "name": "Renamed"}, "PATCH").status_code == 409
    assert pw(f"/{pid}", {"version": 2, "archived": False}, "PATCH").status_code == 200


def test_project_files_are_validated_and_private(team):
    c, w, pw, h = team
    client_id, _ = client_with_opportunity(w)
    pid = new_project(pw, client_id)

    def up(name, body):
        return c.post(P + f"/files?project_id={pid}", content=body,
                      headers={**h, "Idempotency-Key": str(uuid4()), "X-Filename": name})

    assert up("run.exe", b"MZ").status_code == 422
    assert up("notes.txt", b"\x00\x01").status_code == 422
    ok = up("scope.txt", b"Scope agreed with client")
    assert ok.status_code == 200
    fid = ok.json()["id"]
    got = c.get(P + f"/files/{fid}")
    assert got.content == b"Scope agreed with client"
    assert "attachment" in got.headers["content-disposition"]
    c.cookies.clear()
    assert c.get(P + f"/files/{fid}").status_code == 401


def test_search_and_activity(team):
    c, w, pw, _ = team
    client_id, _ = client_with_opportunity(w, "Searchable Harbour")
    pid = new_project(pw, client_id, name="Harbour analytics")
    pw("/tasks", {"project_id": pid, "title": "Harbour dashboard wireframe"})
    kinds = {r["kind"] for r in c.get(P + "/search?q=Harbour").json()["items"]}
    assert kinds == {"project", "task"}
    feed = c.get(P + "/activity?size=5").json()
    assert feed["items"][0]["project_name"] == "Harbour analytics" and feed["total"] >= 2


def test_non_founder_denied_projects(team, admin_db):
    c, _, pw, _ = team
    with admin_db.begin() as db:
        db.execute(update(users).where(users.c.id == 2).values(founder=False))
    try:
        for route in ("", "/overview", "/tasks", "/reports/weekly"):
            assert c.get(P + route).status_code == 403
        assert pw("", {"name": "x", "client_id": 1}).status_code == 403
    finally:
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.id == 2).values(founder=True))
    assert ORIGIN
