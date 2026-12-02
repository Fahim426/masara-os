"""Development/test fixture. Never change passwords on a repeated run."""

import json
import secrets
from sqlalchemy import create_engine, select
from .config import db_url, ENV, LOCAL
from .schema import users, seat, demo
from .security import hasher


def seed():
    target = LOCAL / "private" / (ENV + "-founders.json")
    with create_engine(db_url(True)).begin() as db:
        if db.scalar(select(users.c.id).limit(1)):
            if not target.exists():
                raise RuntimeError("Existing founders have no credential handoff file")
            return
        credentials = []
        for i, name in enumerate(["Nora", "Amir", "Leila", "Omar"], 1):
            email = name.lower() + "@masara.test"
            password = secrets.token_urlsafe(24)
            db.execute(
                users.insert().values(
                    id=i,
                    email=email,
                    name=name,
                    password_hash=hasher.hash(password),
                    founder=True,
                    admin=i == 2,
                    active=True,
                )
            )
            credentials.append(
                dict(
                    email=email,
                    password=password,
                    designation=[
                        "Finance founder",
                        "System administrator",
                        "Founder",
                        "Founder",
                    ][i - 1],
                )
            )
        db.execute(seat.insert().values(id=1, holder=1))
        for month, (rev, exp) in enumerate(
            [
                (22000, 13000),
                (29400, 15400),
                (26600, 12800),
                (37100, 18600),
                (40500, 17200),
                (48600, 21400),
            ],
            1,
        ):
            for k, n in [("revenue", rev * 100), ("expenses", exp * 100)]:
                db.execute(demo.insert().values(month=month, metric=k, units=n))
        for k, n in {
            "outstanding": 1840000,
            "projects": 8,
            "New": 12,
            "Qualified": 8,
            "Proposal": 5,
            "Negotiation": 3,
        }.items():
            db.execute(demo.insert().values(month=6, metric=k, units=n))
        target.write_text(json.dumps(credentials, indent=2))


if __name__ == "__main__":
    seed()
