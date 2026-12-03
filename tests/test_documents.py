"""Central Documents hub: access, filters and file metadata (isolated test schema)."""

from sqlalchemy import delete
from backend.config import PREFIX as P
from migrations.runtime_v5 import files as crm_files
from conftest import sign_in


def test_hub_requires_sign_in(client):
    assert client.get(P + "/documents-hub").status_code == 401


def test_hub_lists_filters_and_pages(client, accounts, admin_db):
    with admin_db.begin() as c:
        ids = [
            c.execute(crm_files.insert().values(name=n, content=b"x" * 10)).inserted_primary_key[0]
            for n in ("hub-alpha-brief.txt", "hub-beta-brief.txt")
        ]
    try:
        assert sign_in(client, accounts[0]).status_code == 200
        r = client.get(P + "/documents-hub?q=hub-alpha")
        assert r.status_code == 200
        body = r.json()
        assert [i["name"] for i in body["items"]] == ["hub-alpha-brief.txt"]
        item = body["items"][0]
        assert item["source"] == "crm" and item["size"] == 10
        assert item["download"].endswith(f"/crm/files/{ids[0]}")
        assert set(body["counts"]) == {"billing", "crm", "project", "finance"}
        # source filter, paging and validation
        two = client.get(P + "/documents-hub?source=crm&q=hub-&size=1&page=2").json()
        assert two["total"] == 2 and len(two["items"]) == 1
        assert client.get(P + "/documents-hub?source=nope").status_code == 422
        # CRM attachments carry no date, so a date window excludes them
        assert client.get(P + "/documents-hub?source=crm&start=2020-01-01").json()["total"] == 0
    finally:
        with admin_db.begin() as c:
            c.execute(delete(crm_files).where(crm_files.c.id.in_(ids)))
