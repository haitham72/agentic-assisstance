"""Deterministic screen data for the React app (no LLM). Read-only Core queries over the views.

These are fixed screen queries, not LLM-generated ones, so they live here and not in compiler.py.
"""
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import Integer, Text, and_, column, func, or_, select, table

from app import dates, people
from app.db import AS_OF, ro_engine
from app.metrics import A

AS_OF_DATE = date.fromisoformat(AS_OF[:10])
CATEGORY_LABELS = {"cash": "Cash", "office": "Office", "medical": "Medical"}
STATUS_LABELS = {"on_hold": "On Hold", "approved": "Approved", "paid": "Paid", "rejected": "Rejected",
                 "cancelled": "Cancelled"}
STATUSES = ("pending", "on_hold", "approved", "paid", "rejected", "cancelled")
RANGES = {"all": None, "7d": 7, "30d": 30, "90d": 90}

PEOPLE = table("people", *[column(n, t) for n, t in [
    ("id", Text), ("reference", Text), ("name_en", Text), ("name_ar", Text), ("occupation", Text),
    ("nationality", Text), ("emirates_id", Text), ("photo_url", Text)]])
ATT = table("attachments", column("id", Text), column("request_id", Text), column("kind", Text),
            column("path", Text), column("caption", Text))
# need the Emirates ID for search: join people by person_id
PURCHASE_PERSON = A.join(PEOPLE, PEOPLE.c.reference == A.c.person_reference)


def initials(name):
    parts = [p for p in name.split() if p and p.lower() != "al"]
    return "".join(p[0].upper() for p in parts[:2]) or name[:1].upper()


def status_label(status, role):
    if status == "pending":
        return "In Progress" if role == "staff" else "Pending"
    return STATUS_LABELS[status]


def card(r, role="staff"):
    decided = r["decided_date"] is not None
    return {"id": r["assistance_id"], "reference": r["reference"], "person_reference": r["person_reference"],
            "name_en": r["name_en"], "name_ar": r["name_ar"], "photo_url": r["photo_url"],
            "initials": initials(r["name_en"]), "category": r["category"],
            "category_label": CATEGORY_LABELS[r["category"]],
            "amount_aed": r["approved_amount"] if decided else r["requested_amount"],
            "status": r["status"], "status_label": status_label(r["status"], role),
            "created": r["requested_date"], "attachments_count": r["attachments_count"]}


CARD_COLS = [A.c.assistance_id, A.c.reference, A.c.person_reference, A.c.name_en, A.c.name_ar, A.c.photo_url,
             A.c.category, A.c.approved_amount, A.c.requested_amount, A.c.decided_date, A.c.status,
             A.c.requested_date, A.c.attachments_count]
NEWEST = (A.c.requested_date.desc(), A.c.reference.desc())


def _rows(conn, stmt):
    return [r._mapping for r in conn.execute(stmt)]


def by_category(conn, extra=None):
    """Paid grants and gross paid AED per category (all three categories, zeros included)."""
    stmt = (select(A.c.category, func.count().label("n"), func.coalesce(func.sum(A.c.paid_amount), 0).label("amt"))
            .where(and_(A.c.is_paid == 1, *(extra or []))).group_by(A.c.category))
    got = {r["category"]: r for r in _rows(conn, stmt)}
    return [{"category": c, "label": CATEGORY_LABELS[c], "count": got[c]["n"] if c in got else 0,
             "amount_aed": got[c]["amt"] if c in got else 0} for c in ("cash", "office", "medical")]


def home(role="staff", engine=None):
    with (engine or ro_engine()).connect() as conn:
        total = conn.execute(select(func.coalesce(func.sum(A.c.paid_amount), 0))).scalar()
        today = _rows(conn, select(*CARD_COLS).where(A.c.requested_date == AS_OF_DATE.isoformat())
                      .order_by(*NEWEST).limit(50))
        label = "Today"
        if not today:
            label = "Latest"
            today = _rows(conn, select(*CARD_COLS).order_by(*NEWEST).limit(5))
        return {"total_assistance_aed": total, "as_of": AS_OF_DATE.isoformat(),
                "by_category": by_category(conn),
                "today": {"label": label, "count": len(today), "items": [card(r, role) for r in today]}}


def list_requests(status=None, category=None, q=None, limit=50, offset=0, role="staff", engine=None):
    conds = []
    if status:
        conds.append(A.c.status == status)
    if category:
        conds.append(A.c.category == category)
    if q and q.strip():
        like = f"%{q.strip().lower().replace('%', '').replace('_', '')}%"
        conds.append(or_(func.lower(A.c.name_en).like(like), A.c.name_ar.like(like),
                         func.lower(A.c.reference).like(like), func.lower(A.c.person_reference).like(like),
                         func.lower(PEOPLE.c.emirates_id).like(like)))
    where = and_(*conds) if conds else None
    base = select(*CARD_COLS).select_from(PURCHASE_PERSON)
    cnt = select(func.count()).select_from(PURCHASE_PERSON)
    if where is not None:
        base, cnt = base.where(where), cnt.where(where)
    with (engine or ro_engine()).connect() as conn:
        total = conn.execute(cnt).scalar()
        rows = _rows(conn, base.order_by(*NEWEST).limit(limit).offset(offset))
    return {"total": total, "items": [card(r, role) for r in rows]}


def request_detail(request_id, role="staff", engine=None):
    cols = CARD_COLS + [A.c.subcategory, A.c.description, A.c.story, A.c.requested_amount, A.c.approved_amount,
                        A.c.paid_amount, A.c.is_partial, A.c.created_by, A.c.decided_by, A.c.decided_date,
                        A.c.paid_date, A.c.payment_voucher]
    with (engine or ro_engine()).connect() as conn:
        rows = _rows(conn, select(*{c.name: c for c in cols}.values()).where(A.c.assistance_id == request_id))
        if not rows:
            return None
        r = rows[0]
        atts = _rows(conn, select(ATT).where(ATT.c.request_id == request_id).order_by(ATT.c.id))
    out = card(r, role)
    out.update({"subcategory": r["subcategory"], "subcategory_label": r["subcategory"].replace("_", " ").title(),
                "description": r["description"], "story": r["story"], "requested_aed": r["requested_amount"],
                "approved_aed": r["approved_amount"], "paid_aed": r["paid_amount"],
                "is_partial": bool(r["is_partial"]), "created_by": r["created_by"], "decided_by": r["decided_by"],
                "decided_date": r["decided_date"], "paid_date": r["paid_date"],
                "payment_voucher": r["payment_voucher"],
                "attachments": [{"id": a["id"], "url": f"/files/{a['path']}", "kind": a["kind"],
                                 "caption": a["caption"]} for a in atts],
                "precheck": None})
    return out


def _person_item(p):
    return {"person_reference": p["reference"], "name_en": p["name_en"], "name_ar": p["name_ar"],
            "initials": initials(p["name_en"]), "photo_url": p["photo_url"], "occupation": p["occupation"]}


def search_people(q=None, limit=50, engine=None):
    stmt = select(PEOPLE, func.coalesce(select(func.sum(A.c.paid_amount)).where(
        A.c.person_reference == PEOPLE.c.reference).scalar_subquery(), 0).label("total_paid_aed"))
    if q and q.strip():
        like = f"%{q.strip().lower().replace('%', '').replace('_', '')}%"
        stmt = stmt.where(or_(func.lower(PEOPLE.c.name_en).like(like), PEOPLE.c.name_ar.like(like),
                              func.lower(PEOPLE.c.reference).like(like), func.lower(PEOPLE.c.emirates_id).like(like)))
    with (engine or ro_engine()).connect() as conn:
        rows = _rows(conn, stmt.order_by(PEOPLE.c.reference).limit(limit))
    return {"items": [{**_person_item(r), "total_paid_aed": r["total_paid_aed"]} for r in rows]}


def person_profile(reference, range_="all", role="staff", engine=None):
    with (engine or ro_engine()).connect() as conn:
        prow = _rows(conn, select(PEOPLE).where(PEOPLE.c.reference == reference.upper()))
        if not prow:
            return None
        p = prow[0]
        extra = [A.c.person_reference == p["reference"]]
        days = RANGES[range_]
        if days:      # last N days ending on the as_of date, by creation date
            start = AS_OF_DATE - timedelta(days=days - 1)
            extra += [A.c.requested_date >= start.isoformat(), A.c.requested_date < (AS_OF_DATE + timedelta(days=1)).isoformat()]
        items = _rows(conn, select(*CARD_COLS).where(and_(*extra)).order_by(*NEWEST).limit(200))
        total = conn.execute(select(func.coalesce(func.sum(A.c.paid_amount), 0)).where(and_(*extra))).scalar()
        n = conn.execute(select(func.count()).where(and_(*extra))).scalar()
        cats = by_category(conn, extra)
    return {"person": {**_person_item(p), "nationality": p["nationality"],
                       "emirates_id_masked": people.mask_eid(p["emirates_id"])},
            "total_assistance_aed": total, "requests_count": n, "by_category": cats,
            "items": [card(r, role) for r in items]}
