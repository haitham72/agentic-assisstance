"""Person lookup in Python (never by the LLM). Reads v_exec_people only."""
import difflib
import re
import unicodedata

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


# ---- Name matching (Python only, never the LLM): normalize, then exact -> sound-alike -> "did you mean" ----
# Speech-to-text mangles Gulf names ("Roshet"/"Roshan" for Rashed, "احمد" without hamza). Every name is compared in a
# normalized form against the cached name list; the database is then read ONCE by reference (keeps the SQL cap).
NAME_STOP = {"al", "bin", "bint", "abu", "el", "بن", "بنت", "ابو", "ال"}
_AR_MARKS = re.compile(r"[\u064B-\u0652\u0670\u0640]")                   # harakat + tatweel
# ى is NOT folded to ي: "على" (on) must never become "علي" (Ali).
_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ؤ": "و", "ئ": "ي"})
_AR_SOUND = str.maketrans({"د": "ت", "ط": "ت", "ص": "س", "ث": "س", "ذ": "ز", "ظ": "ز", "ض": "ز", "ق": "ك"})
_LATIN_DIGRAPHS = (("kh", "k"), ("gh", "g"), ("ch", "s"), ("sh", "s"), ("ph", "f"), ("th", "t"), ("dh", "t"))
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_directory = {}
_indexes = {}


def norm(token):
    """One name word, normalized: lower case; Arabic hamza and taa-marbuta folded, harakat and the
    ال prefix dropped (أحمد = احمد, فاطمة = فاطمه, المنصوري = منصوري)."""
    t = unicodedata.normalize("NFKC", token).lower().strip(".,?!؟،:;'\"()[]")
    if _ARABIC.search(t):
        t = _AR_MARKS.sub("", t).translate(_AR_FOLD)
        if t.startswith("ال") and len(t) > 4:
            t = t[2:]
    return t


def directory(engine=None):
    """[(person_reference, name_en, name_ar)] read once per database: spelling only, never a data query."""
    import app.db
    key = str(getattr(app.db, "DB_PATH", ""))
    if key not in _directory:
        stmt = select(P.c.person_reference, P.c.name_en, P.c.name_ar).order_by(P.c.person_reference)
        with (engine or ro_engine()).connect() as c:
            _directory[key] = [(r, en or "", ar or "") for r, en, ar in c.execute(stmt)]
    return _directory[key]


def _index(engine=None):
    """Per person: normalized first names, family words, all words (both scripts)."""
    import app.db
    key = str(getattr(app.db, "DB_PATH", ""))
    if key not in _indexes:
        rows = []
        for ref, en, ar in directory(engine):
            first, family = set(), set()
            for full in (en, ar):
                words = [norm(w) for w in full.split()]
                words = [w for w in words if w and w not in NAME_STOP]
                if words:
                    first.add(words[0])
                    family.update(words[1:])
            rows.append((ref, first, family, first | family))
        families = {w for _, _, fam, _ in rows for w in fam}
        _indexes[key] = (rows, families)
    return _indexes[key]


def name_words(text, engine=None):
    """Normalized name words of `text` without al/bin/...; "alketbi" -> "ketbi" when ketbi is a known family name."""
    families = _index(engine)[1]
    out = []
    for raw in text.split():
        w = norm(raw)
        if len(w) >= 5 and w[:2] in ("al", "el") and w[2:] in families:
            w = w[2:]
        if w and w not in NAME_STOP:
            out.append(w)
    return out


def sound_key(token):
    """Rough sound key. Latin: kh=k, sh=ch=s, th=dh=t, any first vowel = "a", later vowels dropped, d=t z=s q=c=k
    j=g, doubles collapsed (rashed = rashid, kaled = khalid, ebrahim = ibrahim, umer = omar, ahmad = ahmed).
    Arabic: folded, long vowels after the first letter dropped, د=ت=ط ص=ث=س ذ=ظ=ض=ز ق=ك (راشيت = راشد)."""
    t = norm(token)
    if _ARABIC.search(t):
        t = t[0] + re.sub(r"[اوي]", "", t[1:]).translate(_AR_SOUND) if t else t
        return re.sub(r"(.)\1+", r"\1", t[0] + t[1:]) if t else t
    if not re.fullmatch(r"[a-z]+", t):
        return t
    for a, b in _LATIN_DIGRAPHS:
        t = t.replace(a, b)
    head = "a" if t[0] in "aeiou" else t[0]
    t = head + re.sub(r"[aeiouyw]", "", t[1:])
    t = t.translate(str.maketrans("dzqcj", "tskkg"))
    return re.sub(r"(.)\1+", r"\1", t)


def _edits(a, b):
    """Levenshtein distance (short strings)."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def _same_head(a, b):
    """Same first letter (any two vowels count as the same): "there" is not "dhaheri", "hind" is not "behind"."""
    return a[0] == b[0] or (a[0] in "aeiou" and b[0] in "aeiou")


def similar(a, b):
    """STRICT: is this word of free text the same name? Used to decide whether a question names someone, so a
    common word must never pass (checked on all golden questions: much, month, most, there, behind stay clear)."""
    a, b = norm(a), norm(b)
    if a == b:
        return True
    if len(a) < 3 or len(b) < 3 or not _same_head(a, b):
        return False
    ka, kb = sound_key(a), sound_key(b)
    if ka == kb and len(ka) >= 3:
        return True
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    if len(ka) >= 3 and len(kb) >= 3 and _edits(ka, kb) <= 1 and ratio >= 0.5:      # roshan ~ rashid
        return True
    return len(a) >= 4 and len(b) >= 4 and ratio >= 0.8


def score(q, w):
    """LOOSE: how well a word the user said fits a name word, 0..1. Only used once the word is known to be in the
    PERSON slot (it can only lead to "did you mean", never to an answer about the wrong person by itself)."""
    if q == w:
        return 1.0
    if not q or not w or not _same_head(q, w):
        return 0.0
    kq, kw = sound_key(q), sound_key(w)
    if kq == kw and len(kq) >= 2:
        return 0.95
    if min(len(kq), len(kw)) >= 3 and _edits(kq, kw) <= 1:
        return 0.85                                                  # roshent, rochel, roshan ~ rashid
    if len(q) >= 4 and difflib.SequenceMatcher(None, q, w).ratio() >= 0.75:
        return 0.75
    if max(len(kq), len(kw)) >= 3 and _edits(kq, kw) <= 1:
        return 0.6                                                   # russia ~ rashid: a weak "did you mean" only
    return 0.0


def ranked(name, engine=None):
    """[(score, reference)] best first. One word: the first name counts fully, a family name 0.8. Several words:
    the first word is the first name and the LAST word must fit the family name (the anchor); no family match,
    no candidate (so "kaled al suwaidi" is Khalid Al Suwaidi only, not every Suwaidi)."""
    words = name_words(name, engine)
    if not words:
        return []
    out = []
    for ref, first, family, every in _index(engine)[0]:
        best = lambda q, pool: max((score(q, w) for w in pool), default=0.0)
        if len(words) == 1:
            s = max(best(words[0], first), 0.8 * best(words[0], family))
        else:
            head, tail = best(words[0], first), best(words[-1], family)
            middle = [best(q, every) for q in words[1:-1]]
            s = 0.0 if tail < 0.75 or not head or not all(middle) else (head + tail + sum(middle)) / len(words)
        if s > 0:
            out.append((round(s, 3), ref))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def suggest(name, limit=5, engine=None):
    """References for "did you mean": the best-scoring people (within 0.1 of the best), at most `limit`."""
    r = ranked(name, engine)
    return [ref for s, ref in r if s > r[0][0] - 0.1][:limit] if r else []


def plan_name(name, engine=None):
    """How a spoken/typed name resolves, without SQL: ("exact", refs) every word is in one person's name (normalized);
    ("auto", [ref]) a full name (first + family) that fits ONE person clearly (>= 0.95, 0.1 ahead of the next);
    ("suggest", refs) did-you-mean candidates; ("none", [])."""
    words = name_words(name, engine)
    if not words:
        return "none", []
    exact = [ref for ref, _, _, every in _index(engine)[0] if all(w in every for w in words)]
    if len(words) == 1:                    # one word: people with it as FIRST name win ("علي" = the Alis, not Al Ali)
        firsts = [ref for ref, first, _, _ in _index(engine)[0] if words[0] in first]
        exact = firsts or exact
    if exact:
        return "exact", exact
    r = ranked(name, engine)
    if not r:
        return "none", []
    second = r[1][0] if len(r) > 1 else 0.0
    if len(words) >= 2 and r[0][0] >= 0.95 and r[0][0] - second >= 0.1:
        return "auto", [r[0][1]]
    return "suggest", [ref for s, ref in r if s > r[0][0] - 0.1][:5]


def lookup_many(persons, engine=None):
    """Resolve 1-5 people with ONE query. Returns [(kind, rows)] per person; kind: exact | auto | suggest | none."""
    plans = [plan_name(p.name, engine) if hasattr(p, "name") else ("exact", None) for p in persons]
    conds = [_cond(p) for p in persons if not hasattr(p, "name")]
    refs = sorted({r for _, rs in plans if rs for r in rs})
    if refs:
        conds.append(func.upper(P.c.person_reference).in_(refs))
    if not conds:
        return [(kind, []) for kind, _ in plans]
    cols = FIELDS + ["emirates_id"]
    stmt = select(*[P.c[f] for f in cols]).where(or_(*conds)).order_by(P.c.person_reference)
    with (engine or ro_engine()).connect() as c:
        rows = [dict(zip(cols, r)) for r in c.execute(stmt)]
    out = []
    for p, (kind, rs) in zip(persons, plans):
        if rs is None:
            hits = [r for r in rows if _matches(p, r)]
        else:
            order = {ref: i for i, ref in enumerate(rs)}
            hits = sorted((r for r in rows if r["person_reference"] in order), key=lambda r: order[r["person_reference"]])
        out.append((kind, [{k: v for k, v in r.items() if k != "emirates_id"} for r in hits]))
    return out
