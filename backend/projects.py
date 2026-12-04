"""Phase 3 projects, tasks, daily updates, time and team reporting.

Shares the CRM's founder-only access dependency, so every write takes the same
row lock, requires CSRF and origin checks, and creates use idempotency keys.
Budgets and hours are delivery planning figures: they are never revenue or
expenses and nothing here posts to finance.
"""

import hashlib
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import quote, unquote
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, func, or_, select
from migrations.runtime_v5 import (
    clients,
    comments,
    leads,
    meetings,
    members,
    milestones,
    project_events,
    project_files,
    projects,
    tasks,
    time_entries,
    updates,
)
from .config import PREFIX
from .crm import (
    access,
    command,
    csv_response,
    fail,
    insert,
    now,
    one,
    out,
    owner,
    rows,
    today,
    version,
)
from .schema import users
from .security import record
from . import projects_models as pm
from .ledger import project_summary

router = APIRouter(prefix=PREFIX + "/projects")
ACTIVE = pm.OPEN_STATUSES
CLOSED_TASK = "Done"


# ---------- helpers ----------


def utc_start(d: date):
    """Start of a Dubai calendar day as naive UTC."""
    return datetime.combine(d, time.min) - timedelta(hours=4)


def week_of(d: date):
    start = d - timedelta(days=d.weekday())
    return start, start + timedelta(days=6)


def names(db):
    return dict(db.execute(select(users.c.id, users.c.name)).all())


def pref(i):
    return f"PR-{i:06d}"


def pevent(db, u, project_id, kind, summary, task_id=None, changes=None):
    from fastapi.encoders import jsonable_encoder

    insert(
        db,
        project_events,
        project_id=project_id,
        task_id=task_id,
        actor=u["id"],
        kind=kind,
        summary=summary[:2400],
        changes=jsonable_encoder(changes or {}),
        at=now(),
    )
    record(db, "project." + kind, u["id"])


def is_member(db, project_id, user_id):
    return bool(
        db.scalar(
            select(members.c.id).where(
                members.c.project_id == project_id, members.c.user_id == user_id
            )
        )
    )


def add_member(db, u, project_id, user_id, role="Member", quiet=False):
    owner(db, user_id)
    if is_member(db, project_id, user_id):
        return False
    insert(
        db, members, project_id=project_id, user_id=user_id, role=role, added_at=now()
    )
    if not quiet:
        pevent(
            db,
            u,
            project_id,
            "member.added",
            f"{names(db).get(user_id, 'Founder')} joined as {role}",
            changes={"user_id": user_id, "role": role},
        )
    return True


def open_project(db, i):
    p = one(db, projects, i)
    if p["archived"]:
        fail(409, "This project is archived")
    return p


def client_lead(db, client_id, lead_id):
    one(db, clients, client_id)
    if lead_id:
        lead = one(db, leads, lead_id)
        if lead["client_id"] != client_id:
            fail(422, "The opportunity belongs to a different client")


def counted(column, *cond):
    return (
        select(func.count())
        .select_from(column.table)
        .where(*cond)
        .correlate(projects)
        .scalar_subquery()
    )


def project_select():
    t = today()
    live = and_(tasks.c.project_id == projects.c.id, tasks.c.archived == False)
    return select(
        projects,
        clients.c.name.label("client_name"),
        counted(tasks.c.id, live).label("task_total"),
        counted(tasks.c.id, live, tasks.c.status == CLOSED_TASK).label("task_done"),
        counted(
            tasks.c.id, live, tasks.c.status != CLOSED_TASK, tasks.c.due < t
        ).label("task_overdue"),
        counted(milestones.c.id, milestones.c.project_id == projects.c.id).label(
            "milestone_total"
        ),
        counted(
            milestones.c.id,
            milestones.c.project_id == projects.c.id,
            milestones.c.done == True,
        ).label("milestone_done"),
        counted(members.c.id, members.c.project_id == projects.c.id).label(
            "member_count"
        ),
        select(func.coalesce(func.sum(time_entries.c.minutes), 0))
        .where(time_entries.c.project_id == projects.c.id)
        .correlate(projects)
        .scalar_subquery()
        .label("minutes_logged"),
    ).join(clients, clients.c.id == projects.c.client_id)


def progress(r):
    """Completed share of live tasks; milestones when a project has no tasks yet."""
    if r["status"] == "Completed":
        return 100
    if r["task_total"]:
        return round(r["task_done"] * 100 / r["task_total"])
    if r["milestone_total"]:
        return round(r["milestone_done"] * 100 / r["milestone_total"])
    return 0


def health(r, pct, t):
    if r["status"] in ("Completed", "Cancelled", "On hold"):
        return r["status"]
    due = r["due_date"]
    if due and str(due) < str(t):
        return "Overdue"
    soon = due and str(due) <= str(t + timedelta(days=7))
    if r["task_overdue"] or (soon and pct < 75):
        return "At risk"
    return "On track"


def enrich(db, found):
    who, t = names(db), today()
    for r in found:
        r["ref"] = pref(r["id"])
        r["owner"] = who.get(r["owner_id"], "")
        r["progress"] = progress(r)
        r["health"] = health(r, r["progress"], t)
        r["hours_logged"] = round(float(r["minutes_logged"] or 0) / 60, 2)
    return found


def project_list(db, *cond, limit=None, offset=0, order=None):
    stmt = project_select().where(*cond)
    stmt = stmt.order_by(
        *(order or [projects.c.archived, projects.c.due_date.is_(None), projects.c.due_date, projects.c.id.desc()])
    )
    if limit:
        stmt = stmt.limit(limit).offset(offset)
    return enrich(db, rows(db, stmt))


# ---------- projects ----------


def project_filters(status, owner_id, client_id, q, archived, member_id=None):
    cond = [projects.c.archived == archived]
    if status == "open":
        cond.append(projects.c.status.in_(ACTIVE))
    elif status:
        cond.append(projects.c.status == status)
    if owner_id:
        cond.append(projects.c.owner_id == owner_id)
    if client_id:
        cond.append(projects.c.client_id == client_id)
    if member_id:
        cond.append(
            projects.c.id.in_(
                select(members.c.project_id).where(members.c.user_id == member_id)
            )
        )
    if q:
        like = "%" + q.strip() + "%"
        ref = re.fullmatch(r"(?i)pr-?0*(\d+)", q.strip())
        cond.append(
            or_(
                projects.c.name.like(like),
                clients.c.name.like(like),
                *([projects.c.id == int(ref.group(1))] if ref else []),
            )
        )
    return cond


@router.get("")
def list_projects(
    status: str = "",
    owner_id: int | None = None,
    client_id: int | None = None,
    member_id: int | None = None,
    q: str = Query("", max_length=180),
    archived: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(25, ge=1, le=100),
    ctx=Depends(access),
):
    db = ctx[0]
    cond = project_filters(status, owner_id, client_id, q, archived, member_id)
    total = db.scalar(
        select(func.count())
        .select_from(projects.join(clients, clients.c.id == projects.c.client_id))
        .where(*cond)
    )
    return {
        "items": project_list(db, *cond, limit=size, offset=(page - 1) * size),
        "total": total,
    }


@router.post("")
def create_project(b: pm.ProjectCreate, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        client_lead(db, b.client_id, b.lead_id)
        lead_owner = owner(db, b.owner_id or u["id"])
        data = b.model_dump(exclude={"member_ids", "owner_id"})
        i = insert(
            db,
            projects,
            **data,
            owner_id=lead_owner,
            created_by=u["id"],
            created_at=now(),
            updated_at=now(),
            completed_at=now() if b.status == "Completed" else None,
        )
        pevent(db, u, i, "project.created", f"Created project {b.name}")
        add_member(db, u, i, lead_owner, "Project lead", quiet=True)
        for uid in dict.fromkeys(b.member_ids):
            add_member(db, u, i, uid, quiet=True)
        team = [
            r[0]
            for r in db.execute(
                select(users.c.name)
                .join(members, members.c.user_id == users.c.id)
                .where(members.c.project_id == i)
            )
        ]
        pevent(db, u, i, "team.set", "Team: " + ", ".join(team))
        return {"id": i, "ref": pref(i)}

    return command(request, db, u, b, add)


@router.get("/projects.csv")
def projects_csv(
    status: str = "",
    owner_id: int | None = None,
    client_id: int | None = None,
    q: str = Query("", max_length=180),
    archived: bool = False,
    ctx=Depends(access),
):
    db, u = ctx
    found = project_list(db, *project_filters(status, owner_id, client_id, q, archived))
    return csv_response(
        db,
        u,
        "projects.csv",
        [
            "Ref", "Project", "Client", "Lead founder", "Status", "Health", "Priority",
            "Start", "Deadline", "Progress %", "Tasks", "Done", "Overdue",
            "Planned budget (AED, not revenue)", "Estimated hours", "Logged hours",
        ],
        [
            [
                r["ref"], r["name"], r["client_name"], r["owner"], r["status"],
                r["health"], r["priority"], r["start_date"] or "", r["due_date"] or "",
                r["progress"], r["task_total"], r["task_done"], r["task_overdue"],
                r["budget"] or "", r["estimated_hours"] or "", r["hours_logged"],
            ]
            for r in found
        ],
        "project.export.projects",
    )


@router.get("/{i:int}")
def project_detail(i: int, ctx=Depends(access)):
    db = ctx[0]
    found = project_list(db, projects.c.id == i)
    if not found:
        fail(404, "Record not found")
    p = found[0]
    who = names(db)
    p["lead_ref"] = f"LD-{p['lead_id']:06d}" if p["lead_id"] else None
    p["lead_name"] = (
        db.scalar(select(leads.c.name).where(leads.c.id == p["lead_id"]))
        if p["lead_id"]
        else None
    )
    p["members"] = rows(
        db,
        select(members.c.user_id, members.c.role, members.c.added_at, users.c.name)
        .join(users, users.c.id == members.c.user_id)
        .where(members.c.project_id == i)
        .order_by(members.c.id),
    )
    ms = rows(
        db,
        select(
            milestones,
            select(func.count())
            .where(milestones.c.id == tasks.c.milestone_id, tasks.c.archived == False)
            .correlate(milestones)
            .scalar_subquery()
            .label("task_total"),
            select(func.count())
            .where(
                milestones.c.id == tasks.c.milestone_id,
                tasks.c.archived == False,
                tasks.c.status == CLOSED_TASK,
            )
            .correlate(milestones)
            .scalar_subquery()
            .label("task_done"),
        )
        .where(milestones.c.project_id == i)
        .order_by(milestones.c.position, milestones.c.id),
    )
    p["milestones"] = ms
    p["status_counts"] = {
        s: c
        for s, c in db.execute(
            select(tasks.c.status, func.count())
            .where(tasks.c.project_id == i, tasks.c.archived == False)
            .group_by(tasks.c.status)
        )
    }
    p["meetings"] = rows(
        db,
        select(meetings).where(meetings.c.project_id == i).order_by(meetings.c.at.desc()),
    )
    for r in p["meetings"]:
        r["owner"] = who.get(r["owner_id"], "")
    p["files"] = rows(
        db,
        select(
            project_files.c.id,
            project_files.c.name,
            project_files.c.task_id,
            project_files.c.uploaded_by,
            project_files.c.at,
        )
        .where(project_files.c.project_id == i)
        .order_by(project_files.c.id.desc()),
    )
    for r in p["files"]:
        r["uploader"] = who.get(r["uploaded_by"], "")
    p["timeline"] = timeline(db, project_events.c.project_id == i, limit=200)
    # Profitability preparation: delivery effort against the planned budget. Revenue
    # and costs stay empty until invoices and the ledger exist (Phases 4-5).
    est = float(p["estimated_hours"] or 0)
    p["profitability"] = {
        "budget": p["budget"],
        "estimated_hours": p["estimated_hours"],
        "logged_hours": p["hours_logged"],
        "effort_used": round(p["hours_logged"] * 100 / est) if est else None,
        # Phase 4: posted income and costs tagged to this project. Budget stays a plan.
        **project_summary(db, i),
        "note": "Revenue and costs are posted ledger amounts tagged to this project. The budget is a plan, never revenue or expense.",
    }
    p["time_by_member"] = [
        {"user_id": uid, "name": who.get(uid, ""), "hours": round(int(m) / 60, 2)}
        for uid, m in db.execute(
            select(time_entries.c.user_id, func.sum(time_entries.c.minutes))
            .where(time_entries.c.project_id == i)
            .group_by(time_entries.c.user_id)
        )
    ]
    return p


@router.patch("/{i:int}")
def edit_project(i: int, b: pm.ProjectEdit, ctx=Depends(access)):
    db, u = ctx
    old = one(db, projects, i, lock=True)
    version(old, b.version)
    data = b.model_dump(exclude_unset=True, exclude={"version"})
    if old["archived"] and data.get("archived") is not False:
        fail(409, "This project is archived")
    merged = {**old, **data}
    try:
        pm.dates_ok(merged["start_date"], merged["due_date"])
    except ValueError as e:
        fail(422, str(e))
    if "client_id" in data or "lead_id" in data:
        client_lead(db, merged["client_id"], merged["lead_id"])
    for field in ("client_id", "lead_id"):
        if field in data and data[field] != old[field]:
            from migrations.runtime_v7 import documents

            party = documents.c[field]
            conflict = select(documents.c.id).where(
                documents.c.project_id == i, documents.c.number.is_not(None),
                party.is_not(None), party.is_distinct_from(data[field]),
            ).limit(1)
            if field == "client_id":
                from migrations.runtime_v6 import counterparties, lines

                posted = select(lines.c.id).join(counterparties, counterparties.c.id == lines.c.counterparty_id).where(
                    lines.c.project_id == i, counterparties.c.kind == "customer", counterparties.c.client_id.is_not(None),
                    counterparties.c.client_id.is_distinct_from(data[field]),
                ).limit(1)
                if db.scalar(posted):
                    fail(409, "This project has posted customer activity for its current client")
            if db.scalar(conflict):
                fail(409, "This project has issued documents for its current client or lead")
    if "name" in data and not data["name"]:
        fail(422, "Project name is required")
    who = names(db)
    if "status" in data and data["status"] != old["status"]:
        data["completed_at"] = now() if data["status"] == "Completed" else None
        pevent(
            db, u, i, "status.changed", f"{old['status']} → {data['status']}",
            changes={"from": old["status"], "to": data["status"]},
        )
    if data.get("owner_id") and data["owner_id"] != old["owner_id"]:
        owner(db, data["owner_id"])
        add_member(db, u, i, data["owner_id"], "Project lead", quiet=True)
        pevent(
            db, u, i, "owner.changed", "Project lead: " + who.get(data["owner_id"], ""),
            changes={"from": old["owner_id"], "to": data["owner_id"]},
        )
    if "archived" in data and data["archived"] != old["archived"]:
        pevent(db, u, i, "project.archived" if data["archived"] else "project.restored", old["name"])
    own = ("status", "owner_id", "archived", "completed_at")
    fields = [k for k, v in data.items() if k not in own and str(old.get(k) or "") != str(v or "")]
    if fields:
        pevent(db, u, i, "project.updated", ", ".join(fields), changes={"fields": fields})
    db.execute(
        projects.update()
        .where(projects.c.id == i)
        .values(**data, updated_at=now(), version=projects.c.version + 1)
    )
    return {"id": i, "version": old["version"] + 1}


@router.post("/{i:int}/members")
def join(i: int, b: pm.Member, ctx=Depends(access)):
    db, u = ctx
    open_project(db, i)
    if not add_member(db, u, i, b.user_id, b.role or "Member"):
        fail(409, "Already a team member")
    return {"ok": True}


@router.delete("/{i:int}/members/{uid:int}")
def leave(i: int, uid: int, ctx=Depends(access)):
    db, u = ctx
    p = open_project(db, i)
    if uid == p["owner_id"]:
        fail(409, "Assign a different project lead before removing this founder")
    if db.scalar(
        select(func.count()).where(
            tasks.c.project_id == i,
            tasks.c.assignee_id == uid,
            tasks.c.status != CLOSED_TASK,
            tasks.c.archived == False,
        )
    ):
        fail(409, "Reassign this founder's open tasks first")
    gone = db.execute(
        members.delete().where(members.c.project_id == i, members.c.user_id == uid)
    ).rowcount
    if not gone:
        fail(404, "Not a team member")
    pevent(db, u, i, "member.removed", names(db).get(uid, "Founder") + " left the team", changes={"user_id": uid})
    return {"ok": True}


# ---------- milestones ----------


@router.post("/{i:int}/milestones")
def add_milestone(i: int, b: pm.MilestoneIn, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        open_project(db, i)
        pos = db.scalar(
            select(func.coalesce(func.max(milestones.c.position), 0)).where(
                milestones.c.project_id == i
            )
        )
        m = insert(
            db, milestones, project_id=i, name=b.name, due=b.due, position=pos + 1,
            created_at=now(),
        )
        pevent(db, u, i, "milestone.added", b.name + (f" · due {b.due}" if b.due else ""))
        return {"id": m}

    return command(request, db, u, b, add)


@router.patch("/milestones/{m:int}")
def edit_milestone(m: int, b: pm.MilestoneEdit, ctx=Depends(access)):
    db, u = ctx
    old = one(db, milestones, m)
    open_project(db, old["project_id"])
    data = b.model_dump(exclude_unset=True)
    if "done" in data and data["done"] != old["done"]:
        data["completed_at"] = now() if data["done"] else None
        pevent(
            db, u, old["project_id"],
            "milestone.completed" if data["done"] else "milestone.reopened",
            data.get("name") or old["name"],
        )
    elif data:
        pevent(db, u, old["project_id"], "milestone.updated", data.get("name") or old["name"])
    if data:
        db.execute(milestones.update().where(milestones.c.id == m).values(**data))
    return {"id": m}


# ---------- tasks ----------


SUB = tasks.alias("sub")


def task_rows(db, *cond, limit=None, offset=0):
    stmt = (
        select(
            tasks,
            projects.c.name.label("project_name"),
            milestones.c.name.label("milestone_name"),
            select(func.count())
            .where(SUB.c.parent_id == tasks.c.id, SUB.c.archived == False)
            .correlate(tasks)
            .scalar_subquery()
            .label("subtask_total"),
            select(func.count())
            .where(
                SUB.c.parent_id == tasks.c.id,
                SUB.c.archived == False,
                SUB.c.status == CLOSED_TASK,
            )
            .correlate(tasks)
            .scalar_subquery()
            .label("subtask_done"),
            select(func.count())
            .select_from(comments)
            .where(comments.c.task_id == tasks.c.id)
            .correlate(tasks)
            .scalar_subquery()
            .label("comment_count"),
        )
        .join(projects, projects.c.id == tasks.c.project_id)
        .outerjoin(milestones, milestones.c.id == tasks.c.milestone_id)
        .where(*cond)
        .order_by(
            tasks.c.status == CLOSED_TASK,
            tasks.c.due.is_(None),
            tasks.c.due,
            tasks.c.position,
            tasks.c.id,
        )
    )
    if limit:
        stmt = stmt.limit(limit).offset(offset)
    found = rows(db, stmt)
    who = names(db)
    for r in found:
        r["assignee"] = who.get(r["assignee_id"], "")
        r["ref"] = f"TK-{r['id']:06d}"
    return found


def task_filters(project_id, assignee_id, status, state, q, top, archived=False):
    t = today()
    cond = [tasks.c.archived == archived, projects.c.archived == False]
    if project_id:
        cond.append(tasks.c.project_id == project_id)
    if assignee_id:
        cond.append(tasks.c.assignee_id == assignee_id)
    if status:
        cond.append(tasks.c.status == status)
    if top:
        cond.append(tasks.c.parent_id.is_(None))
    opened = tasks.c.status != CLOSED_TASK
    if state == "open":
        cond.append(opened)
    elif state == "overdue":
        cond += [opened, tasks.c.due < t]
    elif state == "today":
        cond += [opened, tasks.c.due == t]
    elif state == "week":
        cond += [opened, tasks.c.due >= t, tasks.c.due <= t + timedelta(days=7)]
    elif state == "done":
        cond.append(tasks.c.status == CLOSED_TASK)
    if q:
        like = "%" + q.strip() + "%"
        ref = re.fullmatch(r"(?i)tk-?0*(\d+)", q.strip())
        cond.append(
            or_(tasks.c.title.like(like), *([tasks.c.id == int(ref.group(1))] if ref else []))
        )
    return cond


@router.get("/tasks")
def list_tasks(
    project_id: int | None = None,
    assignee_id: int | None = None,
    status: str = "",
    state: str = "all",
    q: str = Query("", max_length=180),
    top: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=300),
    ctx=Depends(access),
):
    db = ctx[0]
    cond = task_filters(project_id, assignee_id, status, state, q, top)
    total = db.scalar(
        select(func.count())
        .select_from(tasks.join(projects, projects.c.id == tasks.c.project_id))
        .where(*cond)
    )
    return {"items": task_rows(db, *cond, limit=size, offset=(page - 1) * size), "total": total}


@router.get("/tasks.csv")
def tasks_csv(
    project_id: int | None = None,
    assignee_id: int | None = None,
    status: str = "",
    state: str = "all",
    q: str = Query("", max_length=180),
    ctx=Depends(access),
):
    db, u = ctx
    found = task_rows(db, *task_filters(project_id, assignee_id, status, state, q, False))
    return csv_response(
        db,
        u,
        "tasks.csv",
        ["Ref", "Task", "Project", "Milestone", "Parent", "Assignee", "Status", "Priority",
         "Due", "Estimate (h)", "Completed (UTC)"],
        [
            [r["ref"], r["title"], r["project_name"], r["milestone_name"] or "",
             f"TK-{r['parent_id']:06d}" if r["parent_id"] else "", r["assignee"],
             r["status"], r["priority"], r["due"] or "", r["estimate_hours"] or "",
             r["completed_at"] or ""]
            for r in found
        ],
        "project.export.tasks",
    )


def check_task_links(db, project_id, milestone_id=None, assignee_id=None, parent_id=None):
    if milestone_id and one(db, milestones, milestone_id)["project_id"] != project_id:
        fail(422, "The milestone belongs to a different project")
    if assignee_id and not is_member(db, project_id, assignee_id):
        fail(422, "Assign tasks to a member of the project team")
    if parent_id:
        parent = one(db, tasks, parent_id)
        if parent["project_id"] != project_id:
            fail(422, "The parent task belongs to a different project")
        if parent["parent_id"]:
            fail(422, "Subtasks cannot have their own subtasks")


@router.post("/tasks")
def create_task(b: pm.TaskCreate, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        open_project(db, b.project_id)
        check_task_links(db, b.project_id, b.milestone_id, b.assignee_id, b.parent_id)
        pos = db.scalar(
            select(func.coalesce(func.max(tasks.c.position), 0)).where(
                tasks.c.project_id == b.project_id
            )
        )
        i = insert(
            db,
            tasks,
            **b.model_dump(),
            position=pos + 1,
            created_by=u["id"],
            created_at=now(),
            updated_at=now(),
            completed_at=now() if b.status == CLOSED_TASK else None,
        )
        who = names(db)
        pevent(
            db, u, b.project_id,
            "subtask.created" if b.parent_id else "task.created",
            b.title + (" · " + who.get(b.assignee_id, "") if b.assignee_id else ""),
            task_id=i,
        )
        return {"id": i, "ref": f"TK-{i:06d}"}

    return command(request, db, u, b, add)


@router.get("/tasks/{i:int}")
def task_detail(i: int, ctx=Depends(access)):
    db = ctx[0]
    found = task_rows(db, tasks.c.id == i)
    if not found:
        fail(404, "Record not found")
    t = found[0]
    who = names(db)
    t["subtasks"] = task_rows(db, tasks.c.parent_id == i, tasks.c.archived == False)
    t["comments"] = [
        {**r, "author_name": who.get(r["author"], "")}
        for r in rows(db, select(comments).where(comments.c.task_id == i).order_by(comments.c.id))
    ]
    t["timeline"] = timeline(db, project_events.c.task_id == i, limit=100)
    t["files"] = rows(
        db,
        select(project_files.c.id, project_files.c.name, project_files.c.at)
        .where(project_files.c.task_id == i)
        .order_by(project_files.c.id.desc()),
    )
    minutes = db.scalar(
        select(func.coalesce(func.sum(time_entries.c.minutes), 0)).where(time_entries.c.task_id == i)
    )
    t["hours_logged"] = round(int(minutes) / 60, 2)
    t["parent_title"] = (
        db.scalar(select(tasks.c.title).where(tasks.c.id == t["parent_id"])) if t["parent_id"] else None
    )
    return t


@router.patch("/tasks/{i:int}")
def edit_task(i: int, b: pm.TaskEdit, ctx=Depends(access)):
    db, u = ctx
    old = one(db, tasks, i)
    version(old, b.version)
    open_project(db, old["project_id"])
    data = b.model_dump(exclude_unset=True, exclude={"version"})
    if old["archived"] and data.get("archived") is not False:
        fail(409, "This task is archived")
    if "title" in data and not data["title"]:
        fail(422, "Task title is required")
    check_task_links(
        db,
        old["project_id"],
        data.get("milestone_id"),
        data.get("assignee_id"),
    )
    who = names(db)
    p = old["project_id"]
    if "status" in data and data["status"] != old["status"]:
        data["completed_at"] = now() if data["status"] == CLOSED_TASK else None
        pevent(
            db, u, p,
            "task.completed" if data["status"] == CLOSED_TASK else "task.status",
            f"{old['title']}: {old['status']} → {data['status']}",
            task_id=i,
            changes={"from": old["status"], "to": data["status"]},
        )
    if "assignee_id" in data and data["assignee_id"] != old["assignee_id"]:
        pevent(
            db, u, p, "task.assigned",
            f"{old['title']} → {who.get(data['assignee_id'], 'Unassigned')}",
            task_id=i,
            changes={"from": old["assignee_id"], "to": data["assignee_id"]},
        )
    if "archived" in data and data["archived"] != old["archived"]:
        pevent(db, u, p, "task.archived" if data["archived"] else "task.restored", old["title"], task_id=i)
    own = ("status", "assignee_id", "archived", "completed_at", "position")
    fields = [k for k, v in data.items() if k not in own and str(old.get(k) or "") != str(v or "")]
    if fields:
        pevent(db, u, p, "task.updated", f"{old['title']}: " + ", ".join(fields), task_id=i, changes={"fields": fields})
    db.execute(
        tasks.update()
        .where(tasks.c.id == i)
        .values(**data, updated_at=now(), version=tasks.c.version + 1)
    )
    return {"id": i, "version": old["version"] + 1}


@router.post("/tasks/{i:int}/comments")
def comment(i: int, b: pm.CommentIn, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        t = one(db, tasks, i)
        open_project(db, t["project_id"])
        c = insert(db, comments, task_id=i, author=u["id"], body=b.body, at=now())
        pevent(db, u, t["project_id"], "task.commented", f"{t['title']}: {b.body[:200]}", task_id=i)
        return {"id": c}

    return command(request, db, u, b, add)


# ---------- files ----------


@router.post("/files")
async def upload(
    request: Request,
    project_id: int,
    task_id: int | None = None,
    ctx=Depends(access),
):
    db, u = ctx
    open_project(db, project_id)
    if task_id and one(db, tasks, task_id)["project_id"] != project_id:
        fail(422, "The task belongs to a different project")
    from .crm import take_lock
    from .crm_files import read_upload

    name, content, sha = await read_upload(request)
    take_lock(db)

    def add():
        f = insert(
            db, project_files, project_id=project_id, task_id=task_id, name=name,
            content=content, sha256=sha, uploaded_by=u["id"], at=now(),
        )
        pevent(db, u, project_id, "file.attached", name, task_id=task_id)
        return {"id": f}

    return command(request, db, u, [project_id, task_id, name, sha], add)


@router.get("/files/{i:int}")
def download(i: int, ctx=Depends(access)):
    from .crm_files import TYPES, verified

    db, u = ctx
    row = one(db, project_files, i)
    data = verified(row)
    record(db, "project.file.downloaded", u["id"], f"project_file:{i}", row["name"][:200])
    return Response(
        data,
        media_type=TYPES[Path(row["name"]).suffix.lower()],
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["name"], safe=""),
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---------- daily updates ----------


def update_rows(db, *cond, limit=None):
    stmt = select(updates).where(*cond).order_by(updates.c.day.desc(), updates.c.user_id)
    if limit:
        stmt = stmt.limit(limit)
    who = names(db)
    return [{**r, "name": who.get(r["user_id"], "")} for r in rows(db, stmt)]


@router.get("/updates")
def team_updates(day: date | None = None, ctx=Depends(access)):
    db = ctx[0]
    d = day or today()
    found = {r["user_id"]: r for r in update_rows(db, updates.c.day == d)}
    team = db.execute(
        select(users.c.id, users.c.name).where(users.c.founder == True, users.c.active == True).order_by(users.c.id)
    ).all()
    return {
        "day": str(d),
        "items": [found.get(uid) or {"user_id": uid, "name": name, "missing": True} for uid, name in team],
        "submitted": len(found),
        "team": len(team),
    }


@router.get("/updates/mine")
def my_updates(limit: int = Query(14, ge=1, le=60), ctx=Depends(access)):
    db, u = ctx
    return {"items": update_rows(db, updates.c.user_id == u["id"], limit=limit)}


@router.put("/updates/{day}")
def save_update(day: date, b: pm.DailyUpdate, ctx=Depends(access)):
    """Upsert your own update. Today and yesterday (Dubai) stay editable."""
    db, u = ctx
    t = today()
    if day not in (t, t - timedelta(days=1)):
        fail(422, "Daily updates can be written for today or yesterday only")
    existing = db.scalar(
        select(updates.c.id).where(updates.c.user_id == u["id"], updates.c.day == day)
    )
    values = b.model_dump()
    if existing:
        db.execute(updates.update().where(updates.c.id == existing).values(**values, updated_at=now()))
        record(db, "project.update.revised", u["id"])
    else:
        existing = insert(
            db, updates, user_id=u["id"], day=day, **values, created_at=now(), updated_at=now()
        )
        record(db, "project.update.submitted", u["id"])
    return {"id": existing, "day": str(day)}


# ---------- time tracking (optional) ----------


@router.post("/time")
def log_time(b: pm.TimeIn, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        t = today()
        if b.day > t or b.day < t - timedelta(days=30):
            fail(422, "Log time for today or the previous 30 days")
        open_project(db, b.project_id)
        if not is_member(db, b.project_id, u["id"]):
            fail(422, "Join the project team before logging time")
        if b.task_id and one(db, tasks, b.task_id)["project_id"] != b.project_id:
            fail(422, "The task belongs to a different project")
        i = insert(db, time_entries, user_id=u["id"], **b.model_dump(), created_at=now())
        h, m = divmod(b.minutes, 60)
        pevent(
            db, u, b.project_id, "time.logged",
            f"{h}h {m:02d}m on {b.day}" + (f" · {b.note}" if b.note else ""),
            task_id=b.task_id,
        )
        return {"id": i}

    return command(request, db, u, b, add)


@router.get("/time")
def my_time(week: date | None = None, ctx=Depends(access)):
    db, u = ctx
    start, end = week_of(week or today())
    found = rows(
        db,
        select(time_entries, projects.c.name.label("project_name"), tasks.c.title.label("task_title"))
        .join(projects, projects.c.id == time_entries.c.project_id)
        .outerjoin(tasks, tasks.c.id == time_entries.c.task_id)
        .where(time_entries.c.user_id == u["id"], time_entries.c.day >= start, time_entries.c.day <= end)
        .order_by(time_entries.c.day.desc(), time_entries.c.id.desc()),
    )
    return {"start": str(start), "end": str(end), "items": found, "minutes": sum(r["minutes"] for r in found)}


@router.delete("/time/{i:int}")
def delete_time(i: int, ctx=Depends(access)):
    db, u = ctx
    row = one(db, time_entries, i)
    if row["user_id"] != u["id"]:
        fail(403, "You can remove only your own time entries")
    db.execute(time_entries.delete().where(time_entries.c.id == i))
    pevent(db, u, row["project_id"], "time.removed", f"{row['minutes']} min on {row['day']}", task_id=row["task_id"])
    return {"ok": True}


# ---------- activity, overview, search, reports ----------


def timeline(db, *cond, limit=50, offset=0):
    found = rows(
        db,
        select(project_events, projects.c.name.label("project_name"), tasks.c.title.label("task_title"))
        .join(projects, projects.c.id == project_events.c.project_id)
        .outerjoin(tasks, tasks.c.id == project_events.c.task_id)
        .where(*cond)
        .order_by(project_events.c.id.desc())
        .limit(limit)
        .offset(offset),
    )
    who = names(db)
    for r in found:
        r["actor_name"] = who.get(r["actor"], "")
    return found


@router.get("/activity")
def activity(
    project_id: int | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(30, ge=1, le=100),
    ctx=Depends(access),
):
    db = ctx[0]
    cond = [project_events.c.project_id == project_id] if project_id else []
    return {
        "items": timeline(db, *cond, limit=size, offset=(page - 1) * size),
        "total": db.scalar(select(func.count()).select_from(project_events).where(*cond)),
    }


def overview(db, uid):
    t = today()
    week_start, week_end = week_of(t)
    live = [tasks.c.archived == False, projects.c.archived == False]
    opened = tasks.c.status != CLOSED_TASK
    joined = tasks.join(projects, projects.c.id == tasks.c.project_id)

    def tcount(*cond):
        return db.scalar(select(func.count()).select_from(joined).where(*live, *cond))

    active = project_list(db, projects.c.archived == False, projects.c.status.in_(ACTIVE))
    by_status = {
        s: c
        for s, c in db.execute(
            select(projects.c.status, func.count()).where(projects.c.archived == False).group_by(projects.c.status)
        )
    }
    week_lo, week_hi = utc_start(week_start), utc_start(week_end + timedelta(days=1))
    minutes = lambda *cond: int(
        db.scalar(
            select(func.coalesce(func.sum(time_entries.c.minutes), 0)).where(
                time_entries.c.day >= week_start, time_entries.c.day <= week_end, *cond
            )
        )
    )
    mine = task_rows(db, *live, opened, tasks.c.assignee_id == uid, limit=12)
    submitted = db.scalar(select(func.count()).select_from(updates).where(updates.c.day == t))
    team = db.scalar(select(func.count()).select_from(users).where(users.c.founder == True, users.c.active == True))
    has_update = bool(
        db.scalar(select(updates.c.id).where(updates.c.user_id == uid, updates.c.day == t))
    )
    reminders = [
        {"kind": "task", "id": r["id"], "title": r["title"], "project": r["project_name"],
         "project_id": r["project_id"], "due": r["due"]}
        for r in task_rows(
            db, *live, opened, tasks.c.assignee_id == uid, tasks.c.due <= t + timedelta(days=2), limit=10
        )
    ]
    reminders += [
        {"kind": "milestone", "id": r["id"], "title": r["name"], "project": r["project_name"],
         "project_id": r["project_id"], "due": r["due"]}
        for r in rows(
            db,
            select(milestones, projects.c.name.label("project_name"))
            .join(projects, projects.c.id == milestones.c.project_id)
            .where(
                projects.c.owner_id == uid,
                projects.c.archived == False,
                milestones.c.done == False,
                milestones.c.due <= t + timedelta(days=7),
            )
            .order_by(milestones.c.due)
            .limit(5),
        )
    ]
    return {
        "today": str(t),
        "week": {"start": str(week_start), "end": str(week_end)},
        "active_projects": len(active),
        "by_status": by_status,
        "projects": active[:8],
        "at_risk": sum(1 for p in active if p["health"] in ("At risk", "Overdue")),
        "planned_budget": format(sum(float(p["budget"] or 0) for p in active), ".2f"),
        "open_tasks": tcount(opened),
        "overdue_tasks": tcount(opened, tasks.c.due < t),
        "completed_week": tcount(tasks.c.completed_at >= week_lo, tasks.c.completed_at < week_hi),
        "hours_week": round(minutes() / 60, 2),
        "my_hours_week": round(minutes(time_entries.c.user_id == uid) / 60, 2),
        "my_open": tcount(opened, tasks.c.assignee_id == uid),
        "my_overdue": tcount(opened, tasks.c.assignee_id == uid, tasks.c.due < t),
        "my_due_today": tcount(opened, tasks.c.assignee_id == uid, tasks.c.due == t),
        "my_tasks": mine,
        "my_update_today": has_update,
        "updates_today": submitted,
        "team_size": team,
        "reminders": sorted(reminders, key=lambda r: str(r["due"] or "")),
        "activity": timeline(db, limit=8),
    }


@router.get("/overview")
def overview_route(ctx=Depends(access)):
    db, u = ctx
    return overview(db, u["id"])


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=180), ctx=Depends(access)):
    db = ctx[0]
    like = "%" + q.strip() + "%"
    found = [
        {"kind": "project", "id": r["id"], "name": r["name"], "hint": r["client_name"]}
        for r in rows(
            db,
            select(projects.c.id, projects.c.name, clients.c.name.label("client_name"))
            .join(clients, clients.c.id == projects.c.client_id)
            .where(projects.c.archived == False, or_(projects.c.name.like(like), clients.c.name.like(like)))
            .limit(6),
        )
    ]
    found += [
        {"kind": "task", "id": r["id"], "name": r["title"], "hint": r["project_name"], "project_id": r["project_id"]}
        for r in rows(
            db,
            select(tasks.c.id, tasks.c.title, tasks.c.project_id, projects.c.name.label("project_name"))
            .join(projects, projects.c.id == tasks.c.project_id)
            .where(tasks.c.archived == False, projects.c.archived == False, tasks.c.title.like(like))
            .limit(8),
        )
    ]
    return {"items": found}


def weekly(db, start: date):
    start, end = week_of(start)
    lo, hi = utc_start(start), utc_start(end + timedelta(days=1))
    t = today()
    who = db.execute(
        select(users.c.id, users.c.name).where(users.c.founder == True, users.c.active == True).order_by(users.c.id)
    ).all()
    live = [tasks.c.archived == False, projects.c.archived == False]
    joined = tasks.join(projects, projects.c.id == tasks.c.project_id)
    done_in = and_(tasks.c.completed_at >= lo, tasks.c.completed_at < hi, tasks.c.status == CLOSED_TASK)

    def tcount(*cond):
        return db.scalar(select(func.count()).select_from(joined).where(*live, *cond))

    def mins(*cond):
        return int(
            db.scalar(
                select(func.coalesce(func.sum(time_entries.c.minutes), 0)).where(
                    time_entries.c.day >= start, time_entries.c.day <= end, *cond
                )
            )
        )

    weekdays = sum(1 for k in range(5) if start + timedelta(days=k) <= t)
    people = []
    for uid, name in who:
        ups = update_rows(db, updates.c.user_id == uid, updates.c.day >= start, updates.c.day <= end)
        people.append(
            {
                "user_id": uid,
                "name": name,
                "completed": tcount(done_in, tasks.c.assignee_id == uid),
                # Newest completions first, so a busy week never hides the latest work.
                "completed_titles": list(
                    db.scalars(
                        select(tasks.c.title)
                        .select_from(tasks.join(projects, projects.c.id == tasks.c.project_id))
                        .where(*live, done_in, tasks.c.assignee_id == uid)
                        .order_by(tasks.c.completed_at.desc(), tasks.c.id.desc())
                        .limit(20)
                    )
                ),
                "open": tcount(tasks.c.status != CLOSED_TASK, tasks.c.assignee_id == uid),
                "overdue": tcount(tasks.c.status != CLOSED_TASK, tasks.c.assignee_id == uid, tasks.c.due < t),
                "hours": round(mins(time_entries.c.user_id == uid) / 60, 2),
                "updates": len(ups),
                "expected_updates": weekdays,
                "blockers": [{"day": r["day"], "text": r["blockers"]} for r in ups if r["blockers"].strip()],
            }
        )
    touched = project_list(
        db,
        projects.c.archived == False,
        or_(
            projects.c.status.in_(ACTIVE),
            and_(projects.c.completed_at >= lo, projects.c.completed_at < hi),
        ),
    )
    for p in touched:
        p["completed_week"] = tcount(done_in, tasks.c.project_id == p["id"])
        p["open"] = tcount(tasks.c.status != CLOSED_TASK, tasks.c.project_id == p["id"])
        p["hours_week"] = round(mins(time_entries.c.project_id == p["id"]) / 60, 2)
    return {
        "start": str(start),
        "end": str(end),
        "people": people,
        "projects": touched,
        "totals": {
            "completed": tcount(done_in),
            "hours": round(mins() / 60, 2),
            "updates": sum(p["updates"] for p in people),
            "blockers": sum(len(p["blockers"]) for p in people),
            "overdue": tcount(tasks.c.status != CLOSED_TASK, tasks.c.due < t),
        },
    }


@router.get("/reports/weekly")
def weekly_route(start: date | None = None, ctx=Depends(access)):
    return weekly(ctx[0], start or today())


@router.get("/reports/weekly.csv")
def weekly_csv(start: date | None = None, ctx=Depends(access)):
    db, u = ctx
    r = weekly(db, start or today())
    lines = [["Weekly team report", r["start"] + " to " + r["end"], "", "", "", "", ""]]
    lines.append(["Founder", "Tasks completed", "Open", "Overdue", "Hours logged", "Daily updates", "Blockers"])
    for p in r["people"]:
        lines.append([
            p["name"], p["completed"], p["open"], p["overdue"], p["hours"],
            f"{p['updates']}/{p['expected_updates']}",
            " | ".join(f"{b['day']}: {b['text']}" for b in p["blockers"]),
        ])
    lines.append(["", "", "", "", "", "", ""])
    lines.append(["Project", "Completed this week", "Open", "Progress %", "Hours this week", "Health", "Deadline"])
    for p in r["projects"]:
        lines.append([p["name"], p["completed_week"], p["open"], p["progress"], p["hours_week"], p["health"], p["due_date"] or ""])
    return csv_response(db, u, f"weekly-report-{r['start']}.csv", lines[0], lines[1:], "project.export.weekly")
