import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import ro_engine
from app.server import app

CARD_KEYS = {"id", "reference", "person_reference", "name_en", "name_ar", "photo_url", "initials", "category",
             "category_label", "amount_aed", "status", "status_label", "created", "attachments_count"}


@pytest.fixture
def client(db):
    return TestClient(app)


def q(db, sql, **kw):
    with ro_engine(db).connect() as c:
        return c.execute(text(sql), kw).all()


def test_home_shape_and_values(client, db):
    j = client.get("/api/home?role=staff").json()
    assert set(j) == {"total_assistance_aed", "as_of", "by_category", "today"}
    assert j["as_of"] == "2026-12-07"
    assert j["total_assistance_aed"] == q(db, "select sum(paid_amount) from purchases")[0][0]
    assert [c["category"] for c in j["by_category"]] == ["cash", "office", "medical"]
    assert [c["label"] for c in j["by_category"]] == ["Cash", "Office", "Medical"]
    assert sum(c["amount_aed"] for c in j["by_category"]) == j["total_assistance_aed"]
    assert sum(c["count"] for c in j["by_category"]) == q(db, "select count(*) from purchases where paid_amount>0")[0][0]
    t = j["today"]
    assert set(t) == {"label", "count", "items"} and t["count"] == len(t["items"])
    expect_today = q(db, "select count(*) from purchases where substr(requested_at,1,10)='2026-12-07'")[0][0]
    assert (t["label"] == "Today") == (expect_today > 0)
    assert all(set(i) == CARD_KEYS for i in t["items"])


def test_home_latest_when_nothing_today(client, db, monkeypatch):
    from app import screens
    monkeypatch.setattr(screens, "AS_OF_DATE", __import__("datetime").date(2030, 1, 1))
    t = client.get("/api/home").json()["today"]
    assert t["label"] == "Latest" and t["count"] == 5
    dates = [i["created"] for i in t["items"]]
    assert dates == sorted(dates, reverse=True)


def test_role_changes_pending_label(client):
    st = client.get("/api/requests?status=pending&limit=1&role=staff").json()["items"][0]
    ap = client.get("/api/requests?status=pending&limit=1&role=approver").json()["items"][0]
    assert st["status_label"] == "In Progress" and ap["status_label"] == "Pending"
    assert client.get("/api/home?role=boss").status_code == 422


def test_requests_list_filters_paging_search(client, db):
    j = client.get("/api/requests?limit=5").json()
    assert set(j) == {"total", "items"} and j["total"] == 1210 and len(j["items"]) == 5
    assert all(set(i) == CARD_KEYS for i in j["items"])
    created = [i["created"] for i in j["items"]]
    assert created == sorted(created, reverse=True)
    page2 = client.get("/api/requests?limit=5&offset=5").json()["items"]
    assert {i["id"] for i in page2}.isdisjoint({i["id"] for i in j["items"]})
    f = client.get("/api/requests?status=on_hold&category=cash&limit=200").json()
    assert f["total"] == q(db, "select count(*) from purchases where status='on_hold' and category='cash'")[0][0]
    assert all(i["status"] == "on_hold" and i["category"] == "cash" and i["status_label"] == "On Hold" for i in f["items"])
    assert client.get("/api/requests?q=Saeed&limit=200").json()["total"] == q(
        db, "select count(*) from purchases p join people pe on pe.id=p.person_id where lower(pe.name_en) like '%saeed%'")[0][0]
    eid = q(db, "select emirates_id from people where reference='P001'")[0][0]
    by_eid = client.get(f"/api/requests?q={eid}&limit=200").json()
    assert by_eid["total"] == 12 and {i["person_reference"] for i in by_eid["items"]} == {"P001"}
    ref = j["items"][0]["reference"]
    assert client.get("/api/requests", params={"q": ref}).json()["items"][0]["reference"] == ref
    assert client.get("/api/requests?status=weird").status_code == 422
    assert client.get("/api/requests?category=work").status_code == 422
    assert client.get("/api/requests?limit=0").status_code == 422


def test_card_amount_rule(client, db):
    items = client.get("/api/requests?q=P001&limit=200").json()["items"]
    rejected = next(i for i in items if i["status"] == "rejected")
    pending = next(i for i in items if i["status"] == "pending")
    assert rejected["amount_aed"] == 0 and pending["amount_aed"] == 4000      # decided -> approved, else requested
    paid = [i for i in items if i["status"] == "paid"]
    assert sum(i["amount_aed"] for i in paid) == 47000 and items[0]["initials"] == "AM"


def test_request_detail(client, db):
    rid = q(db, "select id from purchases where reference like 'AssistanceReq/2026/05/%' and paid_amount>0 "
                "and person_id=(select id from people where reference='P001')")[0][0]
    j = client.get(f"/api/requests/{rid}").json()
    assert CARD_KEYS | {"subcategory", "subcategory_label", "description", "story", "requested_aed", "approved_aed",
                        "paid_aed", "is_partial", "created_by", "decided_by", "decided_date", "paid_date",
                        "payment_voucher", "attachments", "precheck"} == set(j)
    assert j["is_partial"] is True and j["requested_aed"] == 8000 and j["approved_aed"] == 6000 == j["paid_aed"]
    assert j["subcategory_label"] == "Small Business Supplies" and j["precheck"] is None
    assert 2 <= len(j["attachments"]) <= 3 and all(a["url"].startswith("/files/tiles/g05_r2") for a in j["attachments"])
    assert re.fullmatch(r"PV/\d{6}/\d{3}", j["payment_voucher"]) and j["paid_date"] == "2026-06-15"
    assert client.get("/api/requests/nope").status_code == 404


def test_people_list_and_search(client):
    j = client.get("/api/people").json()
    assert len(j["items"]) == 50 and set(j["items"][0]) == {"person_reference", "name_en", "name_ar", "initials",
                                                              "photo_url", "occupation", "total_paid_aed"}
    p1 = client.get("/api/people?q=ahmed al mansoori").json()["items"]
    assert [p["person_reference"] for p in p1] == ["P001"] and p1[0]["total_paid_aed"] == 47000
    assert len(client.get("/api/people?q=Saeed").json()["items"]) == 3
    assert client.get("/api/people?q=%D8%A3%D8%AD%D9%85%D8%AF").json()["items"][0]["person_reference"] == "P001"
    assert client.get("/api/people?q=zzzz").json() == {"items": []}


def test_profile(client, db):
    j = client.get("/api/people/P001").json()
    assert set(j) == {"person", "total_assistance_aed", "requests_count", "by_category", "items"}
    assert set(j["person"]) == {"person_reference", "name_en", "name_ar", "initials", "photo_url", "occupation",
                                "nationality", "emirates_id_masked"}
    assert re.fullmatch(r"784-\*{4}-\*{5}-\d", j["person"]["emirates_id_masked"])
    assert j["total_assistance_aed"] == 47000 and j["requests_count"] == 12 and len(j["items"]) == 12
    cats = {c["category"]: c for c in j["by_category"]}
    assert (cats["cash"]["count"], cats["cash"]["amount_aed"]) == (4, 10000) and cats["office"]["count"] == 2
    r30 = client.get("/api/people/P001?range=30d").json()
    assert r30["requests_count"] == 1 and r30["items"][0]["created"] == "2026-11-10"
    assert client.get("/api/people/p001?range=90d").json()["requests_count"] == 3
    assert client.get("/api/people/P001?range=7d").json()["requests_count"] == 0
    assert client.get("/api/people/P001?range=1y").status_code == 422
    assert client.get("/api/people/P999").status_code == 404
    zero = client.get("/api/people/P004").json()
    assert zero["total_assistance_aed"] == 0 and zero["requests_count"] == 3


def test_cors_and_files(client, tmp_path):
    r = client.get("/api/home", headers={"Origin": "http://localhost:5190"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5190"
    r = client.get("/api/home", headers={"Origin": "http://127.0.0.1:5190"})
    assert r.headers["access-control-allow-origin"] == "http://127.0.0.1:5190"
    assert "access-control-allow-origin" not in client.get("/api/home", headers={"Origin": "http://evil.example"}).headers
    assert client.get("/files/manifest.json").status_code == 200
    assert client.get("/files/nope.png").status_code == 404
