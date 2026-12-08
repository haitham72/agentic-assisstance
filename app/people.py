"""Person lookup in Python (never by the LLM). Reads v_exec_people only."""
import difflib
import re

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


def _name_cond(name):
    """Case-insensitive; every token must match a whole word of name_en or name_ar. None if no tokens."""
    tokens = name.lower().split()
    if not tokens:
        return None
    conds = []
    for t in tokens:
        pattern = f"% {_esc(t)} %"
        conds.append(or_(
            (" " + func.lower(P.c.name_en) + " ").like(pattern, escape="\\"),
            (" " + func.lower(P.c.name_ar) + " ").like(pattern, escape="\\")))
    return and_(*conds)


def find_by_name(name, engine=None):
    cond = _name_cond(name)
    return _rows(cond, engine) if cond is not None else []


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


def _cond(person):
    if hasattr(person, "reference"):
        return func.upper(P.c.person_reference) == person.reference.strip().upper()
    if hasattr(person, "emirates_id"):
        return P.c.emirates_id == person.emirates_id.strip()
    return _name_cond(person.name)


def _matches(person, row):
    """Python mirror of _cond for splitting one combined result back per person."""
    if hasattr(person, "reference"):
        return row["person_reference"].upper() == person.reference.strip().upper()
    if hasattr(person, "emirates_id"):
        return row["emirates_id"] == person.emirates_id.strip()
    words = set(f"{row['name_en']} {row['name_ar']}".lower().split())
    return all(t in words for t in person.name.lower().split())


def find_many(persons, engine=None):
    """Several people in ONE query (keeps the per-question SQL cap). Returns one candidate list per person."""
    conds = [c for c in map(_cond, persons) if c is not None]
    if not conds:
        return [[] for _ in persons]
    stmt = select(*[P.c[f] for f in FIELDS + ["emirates_id"]]).where(or_(*conds)).order_by(P.c.person_reference)
    with (engine or ro_engine()).connect() as c:
        rows = [dict(zip(FIELDS + ["emirates_id"], r)) for r in c.execute(stmt)]
    return [[{k: v for k, v in r.items() if k != "emirates_id"} for r in rows if _matches(p, r)] for p in persons]


def find_by_references(references, engine=None):
    return _rows(func.upper(P.c.person_reference).in_([r.upper() for r in references]), engine)


# ---- Spelling / sound-alike matching (speech-to-text mangles names: "Roshet" for "Rashed") ----
NAME_STOP = {"al", "bin", "bint", "abu", "el", "بن", "بنت", "أبو", "ابو", "آل"}
_directory = {}


def directory(engine=None):
    """[(person_reference, name_en, name_ar)] read once per database: spelling only, never a data query."""
    import app.db
    key = str(getattr(app.db, "DB_PATH", ""))
    if key not in _directory:
        stmt = select(P.c.person_reference, P.c.name_en, P.c.name_ar).order_by(P.c.person_reference)
        with (engine or ro_engine()).connect() as c:
            _directory[key] = [(r, en or "", ar or "") for r, en, ar in c.execute(stmt)]
    return _directory[key]


def sound_key(token):
    """Rough Latin sound key: first letter + consonants, d/t z/s q/c/k merged, doubles collapsed.
    rashed, rashid, roshet -> rsht; mohammed, muhammad -> mhmt."""
    t = token.lower()
    if not re.fullmatch(r"[a-z]+", t):
        return t
    t = t[0] + re.sub(r"[aeiouyw]", "", t[1:])
    t = t.translate(str.maketrans("dzqc", "tskk"))
    return re.sub(r"(.)\1+", r"\1", t)


def similar(a, b):
    """Two name words are the same name: equal, same sound key, sound keys of 4+ letters that differ in ONE letter
    (Roshan "rshn" ~ Rashid "rsht"), or a close spelling (Khadeeja ~ Khadija). Checked on all 109 golden
    questions: no common word matches a name ("much", "month", "most" stay clear)."""
    a, b = a.lower(), b.lower()
    if a == b:
        return True
    ka, kb = sound_key(a), sound_key(b)
    if len(a) >= 3 and len(b) >= 3 and ka == kb and len(ka) >= 3:
        return True
    if len(ka) == len(kb) >= 4 and ka[0] == kb[0] and sum(x != y for x, y in zip(ka, kb)) <= 1:
        return True
    return (len(a) >= 4 and len(b) >= 4 and a[0] == b[0]          # "hind" is not "behind"
            and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)


def suggest(name, limit=5, engine=None):
    """References of people whose name sounds like `name` (every word of it), best first. Used only when the
    exact lookup found nobody, to ask "did you mean ...?" instead of a dead end. The FIRST name weighs most:
    "Roshan" offers every Rashid (Rashid Al Ketbi, Rashid Al Muhairi...) before any family-name match."""
    words = [w for w in name.lower().split() if w not in NAME_STOP and len(w) > 1]
    if not words:
        return []
    scored = []
    for ref, en, ar in directory(engine):
        firsts = {n.split()[0].lower() for n in (en, ar) if n}
        own = [w for w in f"{en} {ar}".lower().split() if w not in NAME_STOP]
        best = [max(((2 if o in firsts else 1) * difflib.SequenceMatcher(None, w, o).ratio() for o in own
                     if similar(w, o)), default=0) for w in words]
        if all(best):
            scored.append((-sum(best), ref))
    return [ref for _, ref in sorted(scored)[:limit]]
