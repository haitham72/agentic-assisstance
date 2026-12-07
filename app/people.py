"""Person lookup in Python (never by the LLM). Reads v_exec_people only."""
from sqlalchemy import Integer, Text, column, func, select, table, and_, or_

from app.db import ro_engine

P = table("v_exec_people", *[column(n, t) for n, t in [
    ("person_id", Text), ("person_reference", Text), ("name_en", Text), ("name_ar", Text),
    ("occupation", Text), ("registered_at", Text), ("total_paid_aed", Integer), ("emirates_id", Text)]])

FIELDS = ["person_id", "person_reference", "name_en", "name_ar", "occupation",
          "registered_at", "total_paid_aed"]


def _rows(where, engine):
    stmt = select(*[P.c[f] for f in FIELDS]).where(where).order_by(P.c.person_reference)
    with (engine or ro_engine()).connect() as c:
        return [dict(zip(FIELDS, r)) for r in c.execute(stmt)]


def find_by_reference(reference, engine=None):
    return _rows(func.upper(P.c.person_reference) == reference.strip().upper(), engine)


def _esc(token):
    return token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def find_by_name(name, engine=None):
    """Case-insensitive; every token must match a whole word of name_en or name_ar."""
    tokens = name.lower().split()
    if not tokens:
        return []
    conds = []
    for t in tokens:
        pattern = f"% {_esc(t)} %"
        conds.append(or_(
            (" " + func.lower(P.c.name_en) + " ").like(pattern, escape="\\"),
            (" " + func.lower(P.c.name_ar) + " ").like(pattern, escape="\\")))
    return _rows(and_(*conds), engine)


def mask_eid(eid):
    """784-1986-1625047-4 -> 784-****-*****-4 (never echo a full Emirates ID)."""
    return f"{eid[:3]}-****-*****-{eid[-1]}" if eid else eid


def find_by_emirates_id(eid, engine=None):
    return _rows(P.c.emirates_id == eid.strip(), engine)


def find_people(person, engine=None):
    """person: a PersonRef, PersonEid or PersonName from the QuerySpec. Returns 0, 1 or many candidates."""
    if hasattr(person, "reference"):
        return find_by_reference(person.reference, engine)
    if hasattr(person, "emirates_id"):
        return find_by_emirates_id(person.emirates_id, engine)
    return find_by_name(person.name, engine)
