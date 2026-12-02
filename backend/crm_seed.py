"""Seed explicitly named synthetic opportunities once per local schema."""

from datetime import timedelta
from sqlalchemy import select
from .config import db_url
from sqlalchemy import create_engine
from .crm import create_lead, touch, event, today
from migrations.crm_v3 import lock
from .crm_models import LeadCreate


def seed():
    with create_engine(db_url(True)).begin() as db:
        if db.scalar(
            select(lock.c.initialized).where(lock.c.id == 1).with_for_update()
        ):
            return
        opportunities = [
            (
                "Atlas Studio",
                "Qualified",
                "Referral",
                24500,
                "High",
                "Workflow automation",
            ),
            (
                "Cedar Works",
                "Proposal",
                "Website",
                38000,
                "High",
                "Internal operations portal",
            ),
            ("Forma Labs", "New", "Event", 12500, "Normal", "Discovery workshop"),
            (
                "Northline Design",
                "Negotiation",
                "Referral",
                52000,
                "High",
                "Document intelligence",
            ),
            (
                "Pearl Systems",
                "Discussion",
                "Outbound",
                19500,
                "Normal",
                "Support assistant",
            ),
            (
                "Saffron Office",
                "Contacted",
                "Website",
                8400,
                "Low",
                "Scheduling integration",
            ),
        ]
        for n, (name, stage, source, value, priority, requirement) in enumerate(
            opportunities
        ):
            uid = 1 + n % 4
            u = {"id": uid}
            result = create_lead(
                db,
                u,
                LeadCreate(
                    name=name + " (sample)",
                    owner_id=uid,
                    source=source,
                    value=value,
                    priority=priority,
                    requirement=requirement,
                    email="sales@sample" + str(n) + ".test",
                    next_followup=today() + timedelta(days=n - 1),
                ),
            )
            if stage != "New":
                touch(db, result["id"], stage=stage)
                event(
                    db,
                    u,
                    "stage.changed",
                    "Sample progression · New → " + stage,
                    lead_id=result["id"],
                )
        db.execute(lock.update().where(lock.c.id == 1).values(initialized=1))


if __name__ == "__main__":
    seed()
