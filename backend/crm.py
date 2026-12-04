"""Founder-scoped CRM commands and projections for the local workspace."""

import csv
import hashlib
import io
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit, unquote, quote
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import and_, case, or_, select, func, update
from sqlalchemy.orm import Session
from migrations.runtime_v5 import (
    leads,
    clients,
    contacts,
    enquiries,
    meetings,
    followups,
    events,
    files,
    commands,
    lock,
)
from .schema import users
from .security import identity, record
from .config import engine, PREFIX
from . import crm_models as m

router = APIRouter(prefix=PREFIX + "/crm")
UTC = timezone.utc
DUBAI = timezone(timedelta(hours=4))


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def today():
    return datetime.now(DUBAI).date()


def fail(status, message):
    raise HTTPException(status, message)


def access(request: Request):
    write = request.method not in ("GET", "HEAD")
    with Session(
        engine.execution_options(
            isolation_level="READ COMMITTED" if write else "REPEATABLE READ"
        )
    ) as db:
        user = identity(db, request, write)
        if not user["founder"]:
            record(db, "crm.access.denied", user["id"])
            db.commit()
            fail(403, "Founder access required")
        # Uploads validate and scan first and take the write lock afterwards (``take_lock``).
        if write and not (request.method == "POST" and request.url.path.endswith("/files")):
            take_lock(db)
        yield db, user
        db.commit()


def take_lock(db):
    db.scalar(select(lock.c.id).where(lock.c.id == 1).with_for_update())


def out(row):
    data = dict(row)
    for k, v in data.items():
        if isinstance(v, datetime):
            data[k] = v.replace(tzinfo=UTC).isoformat()
        if isinstance(v, Decimal):
            data[k] = format(v, ".2f")
    return data


def rows(db, stmt):
    return [out(r) for r in db.execute(stmt).mappings()]


def one(db, t, i, lock=False):
    query = select(t).where(t.c.id == i)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if row is None:
        fail(404, "Record not found")
    return out(row)


def owner(db, i):
    if not db.scalar(
        select(users.c.id).where(
            users.c.id == i, users.c.founder == True, users.c.active == True
        )
    ):
        fail(422, "Select an active founder")
    return i


def insert(db, t, **values):
    return db.execute(t.insert().values(**values)).inserted_primary_key[0]


def event(
    db, u, kind, summary, lead_id=None, client_id=None, enquiry_id=None, changes=None
):
    insert(
        db,
        events,
        actor=u["id"],
        kind=kind,
        summary=summary,
        lead_id=lead_id,
        client_id=client_id,
        enquiry_id=enquiry_id,
        changes=jsonable_encoder(changes or {}),
        at=now(),
    )
    record(db, "crm." + kind, u["id"])


def version(row, v):
    if row["version"] != v:
        fail(409, "This record changed. Refresh before saving.")


def command_key(request):
    try:
        return str(UUID(request.headers.get("Idempotency-Key", "")))
    except ValueError:
        fail(422, "A valid Idempotency-Key is required")


def command(request, db, u, payload, fn):
    key = command_key(request)
    import json

    fingerprint = hashlib.sha256(
        json.dumps(
            [request.url.path, request.url.query, jsonable_encoder(payload)],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    existing = (
        db.execute(select(commands).where(commands.c.request_key == key))
        .mappings()
        .first()
    )
    if existing:
        if existing["actor"] != u["id"] or existing["fingerprint"] != fingerprint:
            fail(409, "Request key was already used")
        return existing["result"]
    result = fn()
    insert(
        db,
        commands,
        request_key=key,
        actor=u["id"],
        fingerprint=fingerprint,
        result=result,
    )
    return result


def normalized(name, website):
    try:
        domain = (
            (urlsplit(website if "://" in website else "//" + website).hostname or "")
            .lower()
            .removeprefix("www.")
        )
    except ValueError:
        domain = ""
    return {
        "name_key": re.sub(r"[^\w]+", " ", name.casefold()).strip(),
        "domain_key": domain,
    }


def matches(db, name, email, phone, website):
    keys = normalized(name, website)
    digits = re.sub(r"\D", "", phone).removeprefix("00")
    keys.update(email=email.strip().lower(), phone="+" + digits if digits else "")
    expressions = [leads.c[k] == v for k, v in keys.items() if v]
    return (
        [
            ref(r)
            for r in rows(
                db,
                select(leads.c.id, leads.c.name, leads.c.archived)
                .where(or_(*expressions))
                .limit(20),
            )
        ]
        if expressions
        else []
    )


def ref(row):
    row["ref"] = f"LD-{row['id']:06d}"
    return row


def parent(db, lead_id=None, client_id=None):
    if not (lead_id or client_id):
        fail(422, "Select a lead or client")
    if lead_id:
        lead = one(db, leads, lead_id)
        if lead["archived"]:
            fail(409, "Archived lead")
        if client_id and lead["client_id"] != client_id:
            fail(422, "Lead and client do not match")
        client_id = lead["client_id"]
    if client_id:
        one(db, clients, client_id)
    return dict(lead_id=lead_id, client_id=client_id)


def optional_parent(db, lead_id, client_id):
    if lead_id or client_id:
        return parent(db, lead_id, client_id)
    return {"lead_id": None, "client_id": None}


def project_link(db, project_id):
    """Internal meetings may belong to a live project (Phase 3)."""
    if project_id:
        from migrations.runtime_v5 import projects

        p = one(db, projects, project_id)
        if p["archived"]:
            fail(409, "This project is archived")


def add_followup(db, u, subject, due, owner_id, p, **links):
    i = insert(db, followups, subject=subject, due=due, owner_id=owner_id, **p, **links)
    event(db, u, "followup.created", f"{subject} · due {due}", enquiry_id=links.get("enquiry_id"), **p)
    return i


def next_due():
    return (
        select(func.min(followups.c.due))
        .where(followups.c.lead_id == leads.c.id, followups.c.done == False)
        .correlate(leads)
        .scalar_subquery()
        .label("next_followup")
    )


def lead_select():
    return select(leads, next_due())


def touch(db, i, **values):
    db.execute(
        update(leads)
        .where(leads.c.id == i)
        .values(version=leads.c.version + 1, updated_at=now(), **values)
    )


@router.get("/duplicates")
def duplicates(
    name: str = "",
    email: str = "",
    phone: str = "",
    website: str = "",
    ctx=Depends(access),
):
    db = ctx[0]
    return {
        "items": matches(db, name, email, phone, website),
        "clients": client_matches(db, name, email, phone),
    }


def client_matches(db, name, email, phone):
    """Existing clients that may be the same organisation (informational)."""
    digits = re.sub(r"\D", "", phone).removeprefix("00")
    terms = []
    key = re.sub(r"[^\w]+", " ", name.casefold()).strip()
    if key:
        terms.append(func.lower(clients.c.name) == key)
    if email.strip():
        terms.append(clients.c.email == email.strip().lower())
    if digits:
        terms.append(clients.c.phone == "+" + digits)
    if not terms:
        return []
    return rows(db, select(clients.c.id, clients.c.name).where(or_(*terms)).limit(10))


def create_lead(db, u, b):
    data = b.model_dump(exclude={"next_followup", "duplicate_reason"})
    found = matches(db, b.name, b.email, b.phone, b.website)
    if found and len(b.duplicate_reason) < 5:
        fail(
            409,
            {
                "message": "Potential duplicate. Review the matches or explain the separate opportunity.",
                "matches": found,
            },
        )
    data["owner_id"] = owner(db, b.owner_id or u["id"])
    i = insert(
        db,
        leads,
        **data,
        **normalized(b.name, b.website),
        initial_owner_id=data["owner_id"],
        stage="New",
        created_at=now(),
        updated_at=now(),
        stage_changed_at=now(),
    )
    event(db, u, "lead.created", f"Created lead {b.name}", lead_id=i)
    if found:
        event(
            db,
            u,
            "duplicate.override",
            b.duplicate_reason,
            lead_id=i,
            changes={"matched_ids": [x["id"] for x in found]},
        )
    if b.next_followup:
        add_followup(
            db, u, "Lead follow-up", b.next_followup, data["owner_id"], {"lead_id": i}
        )
    return {"id": i, "ref": f"LD-{i:06d}"}


@router.post("/leads")
def create(b: m.LeadCreate, request: Request, ctx=Depends(access)):
    db, u = ctx
    return command(request, db, u, b, lambda: create_lead(db, u, b))


def filters(
    q: str = "",
    owner_id: int | None = None,
    source: str = "",
    priority: str = "",
    stage: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
    archived: bool = False,
):
    cond = [leads.c.archived == archived]
    if q:
        cond.append(
            or_(
                contact_search(leads, q),
                leads.c.id == int(q[3:])
                if re.fullmatch(r"LD-\d{1,9}", q.upper())
                else False,
            )
        )
    for k, v in {
        "owner_id": owner_id,
        "source": source,
        "priority": priority,
        "stage": stage,
    }.items():
        if v:
            cond.append(leads.c[k] == v)
    if date_from:
        cond.append(
            leads.c.created_at
            >= datetime.combine(date_from, datetime.min.time()) - timedelta(hours=4)
        )
    if date_to:
        cond.append(
            leads.c.created_at
            < datetime.combine(date_to, datetime.min.time()) + timedelta(hours=20)
        )
    return and_(*cond)


def contact_search(t, q):
    columns = [t.c.name, t.c.phone, t.c.email]
    if t is leads:
        columns.append(t.c.contact)
    conditions = [c.contains(q, autoescape=True) for c in columns]
    digits = re.sub(r"[^0-9]", "", q).removeprefix("00")
    if len(digits) >= 4:
        conditions.append(t.c.phone.contains(digits))
    if t is clients:
        terms = [
            c.contains(q, autoescape=True)
            for c in (contacts.c.name, contacts.c.email, contacts.c.phone)
        ]
        if len(digits) >= 4:
            terms.append(contacts.c.phone.contains(digits))
        conditions.append(t.c.id.in_(select(contacts.c.client_id).where(or_(*terms))))
    return or_(*conditions)


def page_of(db, stmt, page, size):
    return {
        "items": rows(db, stmt.limit(size).offset((page - 1) * size)),
        "total": db.scalar(
            select(func.count()).select_from(stmt.order_by(None).subquery())
        ),
    }


@router.get("/leads")
def list_leads(
    cond=Depends(filters),
    page: int = Query(1, ge=1),
    size: int = Query(30, ge=1, le=100),
    ctx=Depends(access),
):
    data = page_of(
        ctx[0], lead_select().where(cond).order_by(leads.c.id.desc()), page, size
    )
    for r in data["items"]:
        ref(r)
    return data


@router.get("/leads.csv")
def export(cond=Depends(filters), ctx=Depends(access)):
    db, u = ctx
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Reference",
            "Company or individual",
            "Contact",
            "Email",
            "Phone",
            "Stage",
            "Priority",
            "Owner",
            "Opportunity AED",
            "Source",
        ]
    )
    for r in db.execute(
        select(leads, users.c.name.label("owner"))
        .join(users, users.c.id == leads.c.owner_id)
        .where(cond)
        .order_by(leads.c.id)
    ).mappings():
        values = [f"LD-{r['id']:06d}"] + [
            r[k]
            for k in (
                "name",
                "contact",
                "email",
                "phone",
                "stage",
                "priority",
                "owner",
                "value",
                "source",
            )
        ]
        writer.writerow(
            [
                "'" + v
                if isinstance(v, str)
                and (
                    v.lstrip().startswith(("=", "+", "-", "@"))
                    or v.startswith(("\t", "\r", "\n"))
                )
                else v
                for v in values
            ]
        )
    record(db, "crm.leads.exported", u["id"])
    return Response(
        "\ufeff" + buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=masara-leads.csv"},
    )


@router.patch("/leads/{i}")
def edit(i: int, b: m.LeadEdit, ctx=Depends(access)):
    db, u = ctx
    old = one(db, leads, i)
    version(old, b.version)
    if old["archived"]:
        fail(409, "Archived lead")
    data = b.model_dump(exclude_unset=True, exclude={"version", "next_followup"})
    if "name" in data and not b.name:
        fail(422, "Name required")
    if "owner_id" in data:
        owner(db, b.owner_id)
    if "client_id" in data:
        if old["client_id"] and old["client_id"] != b.client_id:
            fail(409, "Client already linked")
        if b.client_id:
            one(db, clients, b.client_id)
            if not old["client_id"]:
                event(db, u, "client.linked", old["name"], i, b.client_id)
    if (
        "lost_reason" in data
        and b.lost_reason
        and data.get("stage", old["stage"]) != "Lost"
    ):
        fail(422, "A loss reason applies to lost leads")
    if "stage" in data and b.stage != old["stage"]:
        if old["stage"] not in m.OPEN or not b.stage:
            fail(409, "Terminal opportunity")
        if b.stage == "Lost" and not b.lost_reason:
            fail(422, "Lost reason required")
        event(
            db,
            u,
            "stage.changed",
            f"{old['stage']} → {b.stage}",
            i,
            changes={"from": old["stage"], "to": b.stage, "reason": b.lost_reason},
        )
        data["stage_changed_at"] = now()
        if b.stage == "Lost":
            data["lost_at"] = now()
    if b.owner_id and old["owner_id"] != b.owner_id:
        event(
            db,
            u,
            "owner.changed",
            f"Assigned to {db.scalar(select(users.c.name).where(users.c.id == b.owner_id))}",
            i,
            changes={"from": old["owner_id"], "to": b.owner_id},
        )
    if "next_followup" in b.model_fields_set:
        existing = (
            db.execute(
                select(followups)
                .where(followups.c.lead_id == i, followups.c.done == False, followups.c.enquiry_id.is_(None), followups.c.meeting_id.is_(None), followups.c.subject=="Lead follow-up")
                .order_by(followups.c.due, followups.c.id)
                .limit(1)
            )
            .mappings()
            .first()
        )
        if existing:
            changes = (
                {"due": b.next_followup}
                if b.next_followup
                else {"done": True, "completed_at": now()}
            )
            db.execute(
                followups.update()
                .where(followups.c.id == existing["id"])
                .values(**changes)
            )
            event(db, u, "followup.changed", existing["subject"], i, changes=changes)
        elif b.next_followup:
            add_followup(
                db,
                u,
                "Lead follow-up",
                b.next_followup,
                b.owner_id or old["owner_id"],
                {"lead_id": i},
            )
    if b.archived or b.stage == "Lost":
        db.execute(
            update(followups)
            .where(followups.c.lead_id == i, followups.c.done == False)
            .values(done=True, completed_at=now())
        )
    touch(
        db,
        i,
        **data,
        **normalized(
            data.get("name", old["name"]), data.get("website", old["website"])
        ),
    )
    # Stage and owner changes have their own timeline events; "Lead updated" covers the rest.
    own_events = ("stage", "lost_reason", "owner_id", "stage_changed_at", "lost_at", "version")
    fields = [k for k, v in data.items() if old.get(k) != v and k not in own_events]
    if b.archived or fields:
        event(
            db,
            u,
            "lead.archived" if b.archived else "lead.updated",
            old["name"],
            i,
            changes={"fields": fields},
        )
    # The new version lets clients chain edits (e.g. two quick board moves) without a reload.
    return {"id": i, "version": db.execute(select(leads.c.version).where(leads.c.id == i)).scalar_one()}


def detail(db, t, i):
    result = one(db, t, i)
    is_lead = t is leads

    def scope(target):
        if is_lead:
            return target.c.lead_id == i
        return or_(
            target.c.client_id == i,
            target.c.lead_id.in_(select(leads.c.id).where(leads.c.client_id == i)),
        )

    for key, table in [
        ("timeline", events),
        ("enquiries", enquiries),
        ("followups", followups),
        ("meetings", meetings),
        ("files", files),
    ]:
        columns = [c for c in table.c if c.name != "content"]
        criterion = scope(table)
        if table is not enquiries and "enquiry_id" in table.c:
            criterion = or_(
                criterion,
                table.c.enquiry_id.in_(select(enquiries.c.id).where(scope(enquiries))),
            )
        result[key] = rows(
            db, select(*columns).where(criterion).order_by(table.c.id.desc())
        )
    # Founder names for the timeline and follow-up owners, so profiles never show a generic "Founder".
    named(result["timeline"], db)
    named(result["followups"], db)
    if is_lead:
        ref(result)
        result["lead_followup"] = min((r["due"] for r in result["followups"] if not r["done"] and r["subject"]=="Lead follow-up" and not r["enquiry_id"] and not r["meeting_id"]),default=None)
        result["next_followup"] = min(
            (r["due"] for r in result["followups"] if not r["done"]), default=None
        )
    else:
        result["leads"] = [
            ref(r) for r in rows(db, lead_select().where(leads.c.client_id == i))
        ]
        result["contacts"] = rows(
            db,
            select(contacts)
            .where(contacts.c.client_id == i)
            .order_by(contacts.c.primary.desc(), contacts.c.id),
        )
    return result


@router.get("/leads/{i}")
def lead_detail(i: int, ctx=Depends(access)):
    return detail(ctx[0], leads, i)


@router.get("/clients/{i}")
def client_detail(i: int, ctx=Depends(access)):
    return detail(ctx[0], clients, i)


@router.get("/clients")
def client_list(
    q: str = "",
    page: int = Query(1, ge=1),
    size: int = Query(30, ge=1, le=100),
    ctx=Depends(access),
):
    stmt = (
        select(clients)
        .where(contact_search(clients, q))
        .order_by(clients.c.name, clients.c.id)
    )
    return page_of(ctx[0], stmt, page, size)


@router.post("/clients")
def new_client(b: m.Client, request: Request, ctx=Depends(access)):
    db, u = ctx

    def create():
        i = insert(db, clients, **b.model_dump())
        event(db, u, "client.created", b.name, client_id=i)
        return {"id": i}

    return command(request, db, u, b, create)


@router.patch("/clients/{i}")
def edit_client(i: int, b: m.ClientEdit, ctx=Depends(access)):
    db, u = ctx
    version(one(db, clients, i), b.version)
    db.execute(
        clients.update()
        .where(clients.c.id == i)
        .values(**b.model_dump(exclude={"version"}), version=b.version + 1)
    )
    event(db, u, "client.updated", b.name, client_id=i)
    return {"id": i}


@router.post("/clients/{i}/contacts")
def contact(i: int, b: m.Contact, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        one(db, clients, i)
        data = b.model_dump()
        if b.primary:
            db.execute(
                contacts.update().where(contacts.c.client_id == i).values(primary=False)
            )
        if not db.scalar(
            select(contacts.c.id).where(contacts.c.client_id == i).limit(1)
        ):
            data["primary"] = True
        cid = insert(db, contacts, client_id=i, **data)
        event(db, u, "contact.added", b.name, client_id=i)
        return {"id": cid}

    return command(request, db, u, b, add)


@router.post("/leads/{i}/convert")
def convert(i: int, b: m.Convert, request: Request, ctx=Depends(access)):
    db, u = ctx

    def convert_once():
        lead = one(db, leads, i)
        version(lead, b.version)
        if lead["archived"] or lead["stage"] not in m.OPEN:
            fail(409, "Only open leads can be converted")
        cid = b.client_id or lead["client_id"]
        if lead["client_id"] and cid != lead["client_id"]:
            fail(409, "Use the linked client")
        if cid:
            one(db, clients, cid)
        else:
            existing = rows(
                db,
                select(clients.c.id, clients.c.name).where(
                    or_(
                        clients.c.name == lead["name"],
                        clients.c.email == lead["email"] if lead["email"] else False,
                    )
                ),
            )
            if existing:
                fail(
                    409,
                    {
                        "message": "Select an existing client to continue",
                        "matches": existing,
                    },
                )
            cid = insert(
                db,
                clients,
                name=lead["name"],
                kind=b.kind,
                status="Active",
                email=lead["email"],
                phone=lead["phone"],
            )
            event(db, u, "client.created", lead["name"], client_id=cid)
        if lead["contact"]:
            found = db.scalar(
                select(contacts.c.id).where(
                    contacts.c.client_id == cid,
                    or_(
                        contacts.c.name == lead["contact"],
                        contacts.c.email == lead["email"] if lead["email"] else False,
                    ),
                )
            )
            if not found:
                insert(
                    db,
                    contacts,
                    client_id=cid,
                    name=lead["contact"],
                    phone=lead["phone"],
                    email=lead["email"],
                    primary=not db.scalar(
                        select(contacts.c.id)
                        .where(contacts.c.client_id == cid)
                        .limit(1)
                    ),
                )
        touch(
            db, i, stage="Won", client_id=cid, won_at=now(), stage_changed_at=now()
        )
        # Winning ends only the automatic sales chase. Tasks a founder scheduled by hand or
        # from a meeting action (e.g. agreeing pilot dates) are post-sale work and stay open.
        db.execute(
            followups.update()
            .where(
                followups.c.lead_id == i,
                followups.c.done == False,
                followups.c.subject == "Lead follow-up",
                followups.c.enquiry_id.is_(None),
                followups.c.meeting_id.is_(None),
            )
            .values(done=True, completed_at=now())
        )
        event(
            db,
            u,
            "lead.converted",
            f"{lead['name']} · {lead['stage']} → Won",
            i,
            cid,
            changes={"from": lead["stage"], "to": "Won"},
        )
        return {"id": i, "client_id": cid}

    return command(request, db, u, b, convert_once)


@router.post("/enquiries")
def enquiry(b: m.Enquiry, request: Request, ctx=Depends(access)):
    db, u = ctx

    def create():
        p = (
            parent(db, b.lead_id, b.client_id)
            if b.lead_id or b.client_id
            else {"lead_id": None, "client_id": None}
        )
        fields = b.model_dump(exclude={"lead_id", "client_id", "owner_id"})
        uid = owner(db, b.owner_id or u["id"])
        i = insert(db, enquiries, **p, **fields, owner_id=uid, created_at=now())
        event(db, u, "enquiry.created", b.requirement, enquiry_id=i, **p)
        if b.followup_date and b.status != "Closed":
            add_followup(
                db, u, "Enquiry follow-up", b.followup_date, uid, p, enquiry_id=i
            )
        return {"id": i}

    return command(request, db, u, b, create)


@router.get("/enquiries")
def enquiry_list(
    page: int = Query(1, ge=1), size: int = Query(30, ge=1, le=100), ctx=Depends(access)
):
    return page_of(
        ctx[0], select(enquiries).order_by(enquiries.c.id.desc()), page, size
    )


@router.get("/meetings")
def meeting_list(page:int=Query(1,ge=1),size:int=Query(30,ge=1,le=100),ctx=Depends(access)):
    return page_of(ctx[0],select(meetings).order_by(meetings.c.at.desc(),meetings.c.id.desc()),page,size)


@router.post("/meetings")
def meeting(b: m.Meeting, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        p = optional_parent(db, b.lead_id, b.client_id)
        uid = owner(db, b.owner_id or u["id"])
        project_link(db, b.project_id)
        i = insert(
            db,
            meetings,
            **p,
            owner_id=uid,
            at=b.at.astimezone(UTC).replace(tzinfo=None),
            **b.model_dump(exclude={"at", "lead_id", "client_id", "owner_id"}),
        )
        if p["lead_id"] or p["client_id"] or not b.project_id:
            event(db, u, "meeting.recorded", b.summary, **p)
        if b.project_id:
            from .projects import pevent

            pevent(db, u, b.project_id, "meeting.recorded", b.summary)
        if b.deadline:
            add_followup(
                db, u, (b.actions or b.summary)[:500], b.deadline, uid, p, meeting_id=i
            )
        return {"id": i}

    return command(request, db, u, b, add)


@router.post("/communications")
def communication(b: m.Communication, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        p = parent(db, b.lead_id, b.client_id)
        event(db, u, "communication.logged", b.summary, **p)
        return {"ok": True}

    return command(request, db, u, b, add)


@router.post("/followups")
def follow(b: m.Followup, request: Request, ctx=Depends(access)):
    db, u = ctx

    def add():
        p = optional_parent(db, b.lead_id, b.client_id)
        return {
            "id": add_followup(
                db, u, b.subject, b.due, owner(db, b.owner_id or u["id"]), p
            )
        }

    return command(request, db, u, b, add)


@router.patch("/followups/{i}")
def complete(i: int, b: m.Done, ctx=Depends(access)):
    db, u = ctx
    old = one(db, followups, i)
    if old["done"] != b.done:
        if not b.done and old["lead_id"]:
            lead = one(db, leads, old["lead_id"])
            if lead["archived"] or lead["stage"] not in m.OPEN:
                fail(409, "Lead closed")
        db.execute(
            followups.update()
            .where(followups.c.id == i)
            .values(done=b.done, completed_at=now() if b.done else None)
        )
        event(
            db,
            u,
            "followup.completed" if b.done else "followup.reopened",
            old["subject"],
            old["lead_id"],
            old["client_id"],
            old["enquiry_id"],
        )
    return {"id": i}


@router.get("/followups")
def followup_list(
    owner_id: int | None = None,
    state: str = "open",
    page: int = Query(1, ge=1),
    size: int = Query(30, ge=1, le=100),
    ctx=Depends(access),
):
    db = ctx[0]
    cond = []
    if owner_id:
        cond.append(followups.c.owner_id == owner_id)
    if state == "overdue":
        cond.append(followups.c.due < today())
    if state == "upcoming":
        cond.append(followups.c.due.between(today(), today() + timedelta(days=6)))
    done = None if state == "all" else state == "done"
    if done is not None:
        cond.append(followups.c.done == done)
    total = db.scalar(select(func.count()).select_from(followups).where(*cond))
    items = followup_rows(db, *cond, limit=0, done=None)
    return {"items": items[(page - 1) * size : page * size], "total": total}


@router.post("/files")
async def upload(
    request: Request,
    lead_id: int | None = None,
    client_id: int | None = None,
    enquiry_id: int | None = None,
    ctx=Depends(access),
):
    db, u = ctx
    if enquiry_id:
        if lead_id or client_id:
            fail(422, "Select one attachment parent")
        e = one(db, enquiries, enquiry_id)
        p = (
            parent(db, e["lead_id"], e["client_id"])
            if e["lead_id"] or e["client_id"]
            else {"lead_id": None, "client_id": None}
        )
    else:
        p = parent(db, lead_id, client_id)
    from .crm_files import read_upload

    name, content, sha = await read_upload(request)
    take_lock(db)

    def add():
        i = insert(
            db, files, **p, enquiry_id=enquiry_id, name=name, content=content, sha256=sha
        )
        event(db, u, "file.attached", name, enquiry_id=enquiry_id, **p)
        return {"id": i}

    return command(request, db, u, [name, sha], add)


@router.get("/files/{i}")
def download(i: int, ctx=Depends(access)):
    db, u = ctx
    row = one(db, files, i)
    from pathlib import Path
    from .crm_files import TYPES, verified

    data = verified(row)
    record(db, "crm.file.downloaded", u["id"], f"crm_file:{i}", row["name"][:200])
    return Response(
        data,
        media_type=TYPES[Path(row["name"]).suffix.lower()],
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(row["name"], safe="")
        },
    )


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=180), ctx=Depends(access)):
    db, _ = ctx
    result = []
    for kind, t in (("lead", leads), ("client", clients)):
        stmt = select(t.c.id, t.c.name).where(contact_search(t, q))
        if t is leads:
            stmt = stmt.where(leads.c.archived == False)
        result.extend(
            dict(kind=kind, **r)
            for r in rows(db, stmt.order_by(t.c.id.desc()).limit(8))
        )
    return {"items": result}


PERIODS = {7: "Last 7 days", 30: "Last 30 days", 90: "Last 90 days", 365: "Last 12 months"}


def period_bounds(days):
    """Inclusive Dubai calendar dates mapped to half-open naive-UTC instants."""
    end = today()
    start = end - timedelta(days=days - 1)

    def to_utc(d):
        return datetime.combine(d, datetime.min.time()) - timedelta(hours=4)

    return start, end, to_utc(start), to_utc(end + timedelta(days=1))


def named(found, db):
    names = dict(db.execute(select(users.c.id, users.c.name)).all())
    for r in found:
        r["owner"] = names.get(r.get("owner_id"), "")
        if "actor" in r:
            r["actor_name"] = names.get(r["actor"], "")
    return found


def followup_rows(db, *cond, limit=8, done=False):
    stmt = (
        select(
            followups,
            leads.c.name.label("lead_name"),
            clients.c.name.label("client_name"),
        )
        .outerjoin(leads, leads.c.id == followups.c.lead_id)
        .outerjoin(clients, clients.c.id == followups.c.client_id)
        .where(*cond)
        .order_by(followups.c.due, followups.c.id)
    )
    if done is not None:
        stmt = stmt.where(followups.c.done == done)
    if limit:
        stmt = stmt.limit(limit)
    return named(rows(db, stmt), db)


def activity_rows(db, *cond, limit=8, offset=0):
    stmt = (
        select(
            events.c.id,
            events.c.kind,
            events.c.summary,
            events.c.at,
            events.c.actor,
            events.c.lead_id,
            events.c.client_id,
            events.c.enquiry_id,
            leads.c.name.label("lead_name"),
            clients.c.name.label("client_name"),
        )
        .outerjoin(leads, leads.c.id == events.c.lead_id)
        .outerjoin(clients, clients.c.id == events.c.client_id)
        .where(*cond)
        .order_by(events.c.id.desc())
    )
    if limit:
        stmt = stmt.limit(limit).offset(offset)
    return named(rows(db, stmt), db)


def overview(db, uid, days=30):
    """CRM metrics computed from MySQL. Definitions: docs/archive/reports/PHASE_2_COMPLETION.md.

    Estimated pipeline value is an opportunity estimate. It is never revenue.
    """
    days = days if days in PERIODS else 30
    start, end, lo, hi = period_bounds(days)
    active = leads.c.archived == False
    in_period = and_(leads.c.created_at >= lo, leads.c.created_at < hi)
    groups = {
        r.stage: r
        for r in db.execute(
            select(
                leads.c.stage,
                func.count().label("n"),
                func.sum(leads.c.value).label("v"),
                func.sum(case((leads.c.value.is_(None), 1), else_=0)).label("missing"),
            )
            .where(active)
            .group_by(leads.c.stage)
        )
    }
    pipeline = [
        dict(
            stage=s,
            count=groups[s].n if s in groups else 0,
            value=format(Decimal(groups[s].v or 0), ".2f") if s in groups else "0.00",
            missing=int(groups[s].missing or 0) if s in groups else 0,
        )
        for s in m.STAGES
    ]
    counts = {p["stage"]: p["count"] for p in pipeline}
    total = sum(counts.values())
    open_value = sum(Decimal(p["value"]) for p in pipeline if p["stage"] in m.OPEN)

    def count(*cond):
        return db.scalar(select(func.count()).select_from(leads).where(active, *cond))

    cohort = count(in_period)
    cohort_won = count(in_period, leads.c.stage == "Won")
    won_value = db.scalar(
        select(func.coalesce(func.sum(leads.c.value), 0)).where(
            active, leads.c.won_at >= lo, leads.c.won_at < hi
        )
    )
    roster = rows(
        db,
        select(users.c.id, users.c.name)
        .where(users.c.founder == True, users.c.active == True)
        .order_by(users.c.name),
    )
    owner_stats = {
        r.owner_id: r
        for r in db.execute(
            select(
                leads.c.owner_id,
                func.count().label("open"),
                func.coalesce(func.sum(leads.c.value), 0).label("value"),
            )
            .where(active, leads.c.stage.in_(m.OPEN))
            .group_by(leads.c.owner_id)
        )
    }
    owner_won = dict(
        db.execute(
            select(leads.c.owner_id, func.count())
            .where(active, leads.c.stage == "Won")
            .group_by(leads.c.owner_id)
        ).all()
    )
    week = followups.c.due.between(today(), today() + timedelta(days=6))
    late = followups.c.due < today()
    mine = followups.c.owner_id == uid

    def count_due(*cond):
        return db.scalar(
            select(func.count())
            .select_from(followups)
            .where(followups.c.done == False, *cond)
        )

    my_leads = named(
        rows(
            db,
            lead_select()
            .where(active, leads.c.stage.in_(m.OPEN), leads.c.owner_id == uid)
            .order_by(leads.c.updated_at.desc(), leads.c.id.desc())
            .limit(6),
        ),
        db,
    )
    for r in my_leads:
        ref(r)
    closed = counts["Won"] + counts["Lost"]

    def owner_row(r):
        s = owner_stats.get(r["id"])
        return dict(
            **r,
            count=s.open if s else 0,
            value=format(Decimal(s.value if s else 0), ".2f"),
            won=owner_won.get(r["id"], 0),
        )

    return dict(
        period=dict(
            days=days,
            label=PERIODS[days],
            start=start.isoformat(),
            end=end.isoformat(),
            timezone="Asia/Dubai",
        ),
        total=total,
        new=cohort,
        new_stage=counts["New"],
        active=sum(counts[s] for s in m.OPEN),
        won=counts["Won"],
        lost=counts["Lost"],
        won_period=count(leads.c.won_at >= lo, leads.c.won_at < hi),
        lost_period=count(leads.c.lost_at >= lo, leads.c.lost_at < hi),
        won_value_period=format(Decimal(won_value or 0), ".2f"),
        conversion=round(cohort_won * 100 / cohort, 1) if cohort else None,
        cohort=cohort,
        cohort_won=cohort_won,
        win_rate=round(counts["Won"] * 100 / closed, 1) if closed else None,
        pipeline_value=format(open_value, ".2f"),
        missing_estimates=sum(p["missing"] for p in pipeline if p["stage"] in m.OPEN),
        pipeline=pipeline,
        sources=rows(
            db,
            select(leads.c.source.label("name"), func.count().label("count"))
            .where(active)
            .group_by(leads.c.source)
            .order_by(func.count().desc(), leads.c.source),
        ),
        lost_reasons=rows(
            db,
            select(leads.c.lost_reason.label("name"), func.count().label("count"))
            .where(active, leads.c.stage == "Lost")
            .group_by(leads.c.lost_reason)
            .order_by(func.count().desc())
            .limit(6),
        ),
        owners=[owner_row(r) for r in roster],
        founders=roster,
        my_active=count(leads.c.stage.in_(m.OPEN), leads.c.owner_id == uid),
        my_leads=my_leads,
        my_upcoming=count_due(week, mine),
        my_overdue=count_due(late, mine),
        # Personal follow-ups due in the period through the coming week.
        my_tasks=dict(
            total=db.scalar(
                select(func.count())
                .select_from(followups)
                .where(mine, followups.c.due.between(start, end + timedelta(days=6)))
            ),
            done=db.scalar(
                select(func.count())
                .select_from(followups)
                .where(
                    mine,
                    followups.c.done == True,
                    followups.c.due.between(start, end + timedelta(days=6)),
                )
            ),
        ),
        upcoming=count_due(week),
        overdue=count_due(late),
        activity=activity_rows(db),
        reminders=followup_rows(
            db, mine, followups.c.due <= today() + timedelta(days=6), limit=12
        ),
        due_company=followup_rows(
            db, followups.c.due <= today() + timedelta(days=6), limit=8
        ),
    )


@router.get("/overview")
def crm_overview(days: int = 30, ctx=Depends(access)):
    return overview(ctx[0], ctx[1]["id"], days)


@router.get("/activity")
def activity_list(
    page: int = Query(1, ge=1),
    size: int = Query(30, ge=1, le=100),
    ctx=Depends(access),
):
    db = ctx[0]
    return {
        "items": activity_rows(db, limit=size, offset=(page - 1) * size),
        "total": db.scalar(select(func.count()).select_from(events)),
    }


PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")


def safe_cell(v):
    """Neutralize spreadsheet formulas in exported text. Plain signed decimals (refunds, credits) stay numeric."""
    if isinstance(v, str) and PLAIN_NUMBER.fullmatch(v):
        return v
    if isinstance(v, str) and (
        v.lstrip().startswith(("=", "+", "-", "@")) or v.startswith(("\t", "\r", "\n"))
    ):
        return "'" + v
    return v


def csv_response(db, u, filename, header, records, action):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(header)
    for r in records:
        writer.writerow([safe_cell(v) for v in r])
    record(db, action, u["id"])
    return Response(
        "﻿" + buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=" + filename},
    )


@router.get("/activity.csv")
def export_activity(ctx=Depends(access)):
    db, u = ctx
    return csv_response(
        db,
        u,
        "masara-crm-activity.csv",
        ["Time (UTC)", "Activity", "Summary", "Lead", "Client", "Founder"],
        [
            [
                r["at"],
                r["kind"],
                r["summary"],
                r["lead_name"] or "",
                r["client_name"] or "",
                r["actor_name"],
            ]
            for r in activity_rows(db, limit=0)
        ],
        "crm.activity.exported",
    )


@router.get("/clients.csv")
def export_clients(ctx=Depends(access)):
    db, u = ctx
    keys = ("name", "kind", "status", "email", "phone", "website", "country")
    return csv_response(
        db,
        u,
        "masara-clients.csv",
        ["Client", "Type", "Status", "Email", "Phone", "Website", "Country"],
        [
            [r[k] for k in keys]
            for r in rows(db, select(clients).order_by(clients.c.name, clients.c.id))
        ],
        "crm.clients.exported",
    )


def revision_of(row):
    import json

    return hashlib.sha256(
        json.dumps(jsonable_encoder(row), sort_keys=True).encode()
    ).hexdigest()


@router.get("/enquiries/{i}")
def enquiry_detail(i: int, ctx=Depends(access)):
    db, _ = ctx
    item = one(db, enquiries, i)
    item["revision"] = revision_of(item)
    item["files"] = rows(
        db, select(files.c.id, files.c.name).where(files.c.enquiry_id == i)
    )
    item["timeline"] = rows(
        db, select(events).where(events.c.enquiry_id == i).order_by(events.c.id.desc())
    )
    return item


@router.patch("/enquiries/{i}")
def revise_enquiry(i: int, b: m.Enquiry, request: Request, ctx=Depends(access)):
    db, u = ctx
    old = one(db, enquiries, i)
    if request.headers.get("If-Match") != revision_of(old):
        fail(409, "Enquiry changed. Refresh before saving.")
    fields = b.model_dump(exclude={"lead_id", "client_id", "owner_id"})
    p = (
        parent(db, b.lead_id, b.client_id)
        if b.lead_id or b.client_id
        else {"lead_id": None, "client_id": None}
    )
    if any(old[k] and p[k] != old[k] for k in p):
        fail(409, "Existing enquiry links must be preserved")
    uid = owner(db, b.owner_id or old["owner_id"])
    db.execute(
        enquiries.update()
        .where(enquiries.c.id == i)
        .values(**fields, **p, owner_id=uid)
    )
    db.execute(followups.update().where(followups.c.enquiry_id == i).values(**p))
    open_tasks = followups.update().where(
        followups.c.enquiry_id == i, followups.c.done == False
    )
    if not b.followup_date or b.status == "Closed":
        db.execute(open_tasks.values(done=True, completed_at=now()))
    else:
        n = db.scalar(
            select(followups.c.id)
            .where(followups.c.enquiry_id == i, followups.c.done == False)
            .limit(1)
        )
        if n:
            db.execute(open_tasks.values(due=b.followup_date, owner_id=uid))
        else:
            add_followup(
                db, u, "Enquiry follow-up", b.followup_date, uid, p, enquiry_id=i
            )
    event(
        db,
        u,
        "enquiry.updated",
        b.requirement,
        enquiry_id=i,
        **p,
        changes={"status": b.status, "owner": uid},
    )
    return {"id": i}


@router.get("/meetings/{i}")
def meeting_detail(i: int, ctx=Depends(access)):
    r = one(ctx[0], meetings, i)
    return {**r, "revision": revision_of(r)}


@router.patch("/meetings/{i}")
def revise_meeting(i: int, b: m.Meeting, request: Request, ctx=Depends(access)):
    db, u = ctx
    old = one(db, meetings, i)
    if request.headers.get("If-Match") != revision_of(old):
        fail(409, "Meeting changed. Refresh before saving.")
    p = optional_parent(db, old["lead_id"], old["client_id"])
    uid = owner(db, b.owner_id or old["owner_id"])
    project_link(db, b.project_id)
    db.execute(
        meetings.update()
        .where(meetings.c.id == i)
        .values(
            **b.model_dump(exclude={"lead_id", "client_id", "at", "owner_id"}),
            owner_id=uid,
            at=b.at.astimezone(UTC).replace(tzinfo=None),
        )
    )
    tasks = followups.c.meeting_id == i
    task = db.scalar(
        select(followups.c.id).where(tasks, followups.c.done == False).limit(1)
    )
    if b.deadline:
        if task:
            db.execute(
                followups.update()
                .where(followups.c.id == task)
                .values(
                    due=b.deadline, subject=(b.actions or b.summary)[:500], owner_id=uid
                )
            )
        else:
            add_followup(
                db, u, (b.actions or b.summary)[:500], b.deadline, uid, p, meeting_id=i
            )
    elif task:
        db.execute(
            followups.update()
            .where(followups.c.id == task)
            .values(done=True, completed_at=now())
        )
    event(db, u, "meeting.updated", b.summary, **p)
    return {"id": i}
