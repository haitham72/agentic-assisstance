"""Phase 2b data: household profiles, ground-truth case profiles, tags, severity, attachments and stories.

Everything here is deterministic and uses its own RNGs, so the main random stream (and every other
generated value) is untouched. Called by generate_data.generate() after the request references exist.
"""
import json
import random
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import case_truth as ct  # noqa: E402

NS = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")
CASE_WINDOW = (datetime(2025, 1, 1), datetime(2025, 4, 1))      # "dated near the documents (Jan-Mar 2025)"
CATEGORY_OF = {"family_support": "cash", "rent": "cash", "school_fees": "cash", "debt": "cash", "emergency": "cash",
               "vehicle_repair": "cash", "job_loss": "cash", "treatment": "medical", "medication": "medical",
               "surgery": "medical", "rehabilitation": "medical", "equipment": "office",
               "small_business_supplies": "office", "training": "office", "workspace": "office"}
NEW_DESC = {"vehicle_repair": "Vehicle repair after an accident", "job_loss": "Support after losing my job"}
DOC_KIND = [("invoice", "invoice"), ("quotation", "quote"), ("report", "medical_report"), ("prescription", "prescription"),
            ("contract", "tenancy_contract"), ("letter", "letter"), ("statement", "bank_statement"), ("plan", "treatment_plan"),
            ("bill", "utility_bill")]
FIXTURES = ("P001", "P002", "P003", "P004", "P005", "P006")


def _uid(s):
    return str(uuid.uuid5(NS, s))


def doc_kind(caption):
    c = caption.lower()
    for word, kind in DOC_KIND:
        if word in c:
            return kind
    return "photo"


def _in_window(r):
    return CASE_WINDOW[0] <= r["requested_at"] < CASE_WINDOW[1]


def remap_subcategories(rows, desc):
    """A third of the bulk 'emergency' cash requests become vehicle_repair or job_loss (own RNG)."""
    rng = random.Random("remap")
    for r in rows:
        if r["subcategory"] == "emergency" and r["person"] not in FIXTURES:
            x = rng.random()
            if x < 0.35:
                r["subcategory"] = "vehicle_repair"
            elif x < 0.6:
                r["subcategory"] = "job_loss"
            else:
                continue
            r["description"] = NEW_DESC[r["subcategory"]]


def relabel(r, sub, desc):
    r["subcategory"], r["category"] = sub, CATEGORY_OF[sub]
    r["description"] = desc.get(sub) or NEW_DESC[sub]


def link_attachments(rows, manifest, desc):
    """Each manifest case_id = one coherent case for one person. g01 = one person with vehicle_repair +
    treatment + job_loss requests in Jan-Mar 2025; every other case = one request of that subcategory in the
    same window, a different bulk person each time. Existing requests are relabelled (subcategory/category
    only), so no amount or date changes."""
    rng = random.Random("attach")
    cases = {}
    for t in manifest:
        cases.setdefault(t["case_id"], []).append(t)
    bulk = [r for r in rows if r["person"] not in FIXTURES and _in_window(r)]
    by_person = {}
    for r in sorted(bulk, key=lambda r: (r["requested_at"], r["reference"])):
        by_person.setdefault(r["person"], []).append(r)
    used_people, used_rows, links = set(), set(), []     # links: (row, tile)
    for case_id, tiles in cases.items():
        subs = tiles[0]["subcategories"]
        if len(subs) == 3:                               # the multi-request case
            cands = sorted(p for p, rs in by_person.items() if len(rs) >= 3 and p not in used_people)
            person = cands[rng.randrange(len(cands))]
            chosen = by_person[person][:3]
            for r, sub in zip(chosen, subs):
                relabel(r, sub, desc)
                used_rows.add(r["reference"])
            used_people.add(person)
            for i, tile in enumerate(tiles):
                links.append((chosen[i * len(chosen) // len(tiles)], tile))
            continue
        sub = subs[0]
        pool = [r for p, rs in by_person.items() if p not in used_people for r in rs
                if r["reference"] not in used_rows and r["subcategory"] == sub]
        if not pool:      # none with that subcategory: relabel a same-category request of an unused person
            pool = [r for p, rs in by_person.items() if p not in used_people for r in rs
                    if r["reference"] not in used_rows and r["category"] == CATEGORY_OF[sub]]
        r = sorted(pool, key=lambda r: (r["requested_at"], r["reference"]))[rng.randrange(len(pool))]
        relabel(r, sub, desc)
        used_rows.add(r["reference"]); used_people.add(r["person"])
        links += [(r, t) for t in tiles]
    attachments = []
    for r, t in links:
        r["has_documents"] = 1
        attachments.append({"id": _uid(f"att-{r['reference']}-{t['tile']}"), "reference": r["reference"],
                            "kind": doc_kind(t["caption"]), "path": t["tile"], "caption": t["caption"]})
    return attachments


# A tile may only be spread onto a request whose tags already contain every fact its caption shows.
TILE_FACTS = [("fractur", "fracture"), ("x-ray", "fracture"), ("cast", "fracture"), ("wheelchair", "mobility_impairment"),
              ("fire", "fire"), ("smoke", "fire"), ("crash", "accident"), ("accident", "accident")]


def spread_attachments(rows, manifest, tags_by_ref, already):
    """Display-only: give most documented requests (has_documents=1, none attached yet) 2-3 tiles from the
    manifest case of the same subcategory, keeping only tiles whose caption facts the request's tags confirm.
    Runs AFTER truths/tags/severity/missing_info, so no count, tag or golden answer can change."""
    by_sub = {}
    for t in manifest:
        subs = t["subcategories"]
        case = [x for x in manifest if x["case_id"] == t["case_id"]]
        sub = subs[case.index(t) * len(subs) // len(case)] if len(subs) > 1 else subs[0]   # g01: 3 tiles per request type
        for s in ([sub] if len(subs) > 1 else subs):
            by_sub.setdefault(s, []).append(t)
    out = []
    for r in sorted(rows, key=lambda r: r["reference"]):
        if not r["has_documents"] or r["reference"] in already:
            continue
        have = tags_by_ref.get(r["reference"], set())
        ok = [t for t in by_sub.get(r["subcategory"], [])
              if all(tag in have for word, tag in TILE_FACTS if word in t["caption"].lower())]
        if not ok:
            continue
        rng = random.Random(f"spread-{r['reference']}")
        for t in sorted(rng.sample(ok, min(len(ok), rng.choice((2, 3)))), key=ok.index):
            out.append({"id": _uid(f"spread-{r['reference']}-{t['tile']}"), "reference": r["reference"],
                        "kind": doc_kind(t["caption"]), "path": t["tile"], "caption": t["caption"]})
    return out


CAPTION_FACTS = [("fracture", "fracture"), ("fractured", "fracture"), ("burn", "burn"), ("cancer", "cancer"),
                 ("chemotherapy", "cancer"), ("diabet", "chronic_illness"), ("asthma", "chronic_illness"),
                 ("pregnan", "pregnancy"), ("wheelchair", "mobility_impairment"), ("physiotherapy", "injury")]


def _align_with_documents(t, atts):
    """The attached documents are evidence of the case: the truth must not contradict what they show."""
    text = " ".join(a["caption"].lower() for a in atts)
    if not text:
        return
    if t["subcategory"] in ("treatment", "medication", "surgery", "rehabilitation"):
        for word, cond in CAPTION_FACTS:
            if word in text:
                t["health"]["conditions"] = [{"condition": cond, "person": "self",
                                              "work_impact": t["health"]["conditions"][0]["work_impact"] if t["health"]["conditions"] else "reduced"}]
                break
    if t["subcategory"] == "emergency" and ("fire" in text or "smoke" in text):
        t["cause"]["primary_cause"] = "fire_or_disaster"


def _situations(h, t):
    s = {h["marital_status"] if h["marital_status"] in ("married", "single", "divorced", "widowed") else "single"}
    if h["children_count"]:
        s.add("has_children")
    if (t["employment"]["monthly_income_aed"] or 0) < ct.basic_needs_aed(h) * 0.8:
        s.add("low_income")
    if t["finances"]["debts"]:
        s.add("has_debt")
    if any(c["person"] != "self" for c in t["health"]["conditions"]):
        s.add("sick_family_member")
    if t["cause"]["primary_cause"] == "job_loss":
        s.add("lost_job")
    if any(d["kind"] == "elderly_parent" for d in h["other_dependents"]):
        s.add("elderly_parent")
    return s


def template_story(r, h, t, stories, lang):
    sits = _situations(h, t)
    pool = [s for s in stories if s["subcategory"] == r["subcategory"] and s["lang"] == lang]
    fit = [s for s in pool if set(s["situations"]) <= sits] or pool
    s = fit[random.Random(f"story-{r['reference']}").randrange(len(fit))]
    amount = f"AED {r['requested']:,}" if lang == "en" else f"{r['requested']:,} درهم"
    return s["text"].replace("{amount}", amount).replace("{children}", str(max(1, h["children_count"])))


FACT_PATHS = [("cause", "primary_cause"), ("cause", "event_date"), ("need", "amount_stated_aed"),
              ("need", "deadline_date"), ("need", "deadline_kind"), ("household", "marital_status"),
              ("household", "children_count"), ("employment", "employment_status"), ("employment", "monthly_income_aed"),
              ("employment", "occupation"), ("housing", "housing_tenure"), ("housing", "eviction_risk"),
              ("housing", "emirate"), ("health", "conditions"), ("health", "treatment_cost_aed"), ("finances", "debts")]
LENGTHS = {"short": (3, 4), "medium": (6, 8), "long": (9, 12)}
STYLES = {"short": ["terse", "voice_note"], "medium": ["letter", "facebook_post", "voice_note"],
          "long": ["facebook_post", "letter", "facebook_post"]}


def make_briefs(rows, truths, attached, target=300):
    """~300 briefs: every attachment-linked request, then a round-robin over subcategories. 40% Arabic;
    lengths 20% short / 40% medium / 40% long. `omit` fields stay unknown in the story (null tests)."""
    rng = random.Random("briefs")
    linked = {r for r in attached}
    by_sub = {}
    for r in rows:
        by_sub.setdefault(r["subcategory"], []).append(r)
    picks = [r for r in rows if r["reference"] in linked]
    seen = {r["reference"] for r in picks}
    subs = sorted(by_sub)
    for s in subs:
        rng.shuffle(by_sub[s])
    i = 0
    while len(picks) < target:
        pool = by_sub[subs[i % len(subs)]]
        i += 1
        while pool and pool[-1]["reference"] in seen:
            pool.pop()
        if not pool:
            if all(not by_sub[s] for s in subs):
                break
            continue
        r = pool.pop()
        seen.add(r["reference"]); picks.append(r)
    out = []
    for n, r in enumerate(picks, 1):
        lang = "ar" if rng.random() < 0.4 else "en"
        length = rng.choices(["short", "medium", "long"], [20, 40, 40])[0]
        t = truths[r["reference"]]
        have = [p for p in FACT_PATHS if _get(t, p) not in (None, [], "")]
        rng.shuffle(have)
        lo, hi = LENGTHS[length]
        k = min(rng.randint(lo, hi), len(have))
        facts = {f"{a}.{b}": _get(t, (a, b)) for a, b in have[:k]}
        omit = [f"{a}.{b}" for a, b in have[k:k + 3]]
        out.append({"brief_id": f"B{n:04d}", "request_id": r["id"], "lang": lang, "length": length,
                    "style": rng.choice(STYLES[length]), "facts": facts, "omit": omit,
                    "documents": [a["caption"] for a in attached.get(r["reference"], [])]})
    return out


def _get(t, path):
    return t[path[0]][path[1]]


def enrich(rows, people_rows, seed_dir=None):
    """rows: final request dicts (new references, id set by caller). people_rows: (ref, en, ar, occ, reg, arch)
    plus profile tuples. Returns the extra tables; mutates rows (subcategory/category/story/has_documents)."""
    seed_dir = Path(seed_dir) if seed_dir else ROOT / "seed"
    desc = {}
    for r in rows:
        desc.setdefault(r["subcategory"], r["description"])
    remap_subcategories(rows, desc)
    manifest_path = seed_dir / "attachments" / "manifest.json"
    attachments = link_attachments(rows, json.loads(manifest_path.read_text(encoding="utf-8")), desc) if manifest_path.exists() else []
    stories_path = seed_dir / "stories.jsonl"
    stories = [json.loads(l) for l in stories_path.read_text(encoding="utf-8").splitlines()] if stories_path.exists() else []
    profiles = {p["ref"]: p for p in people_rows}
    households = {ref: ct.household(ref, p["occupation"], p["birth_year"], p["gender"]) for ref, p in profiles.items()}
    att_by_ref = {}
    for a in attachments:
        att_by_ref.setdefault(a["reference"], []).append(a)
    truths, tags, severities, missing = {}, [], {}, {}
    for r in sorted(rows, key=lambda r: r["reference"]):
        h = households[r["person"]]
        t = ct.case_truth(r["reference"], r["subcategory"], r["category"], r["requested"], r["requested_at"],
                          r["has_documents"], h)
        _align_with_documents(t, att_by_ref.get(r["reference"], []))
        truths[r["reference"]] = t
        severities[r["reference"]] = ct.severity(t, r["requested_at"])
        missing[r["reference"]] = ct.missing_info(t, att_by_ref.get(r["reference"], []))
        tags += [(r["reference"], tag) for tag in ct.tags(t)]
        if stories:
            lang = "ar" if random.Random(f"lang-{r['reference']}").random() < 0.4 else "en"
            r["story"] = template_story(r, h, t, stories, lang)
        else:
            r["story"] = ""
    if manifest_path.exists():      # after the truth loop: display-only, changes no tag/severity/missing/brief
        tags_by_ref = {}
        for ref, tag in tags:
            tags_by_ref.setdefault(ref, set()).add(tag)
        attachments = attachments + spread_attachments(rows, json.loads(manifest_path.read_text(encoding="utf-8")),
                                                       tags_by_ref, set(att_by_ref))
    return {"households": households, "truths": truths, "severities": severities, "missing": missing,
            "tags": tags, "attachments": attachments, "att_by_ref": att_by_ref}
