"""Ground-truth case profiles (CaseProfile v1, Plan/INTAKE_EXTRACTION.md) and the Python rules on top of them.

The generator creates the TRUE profile first (deterministic, own RNG per person / per request), then Python
rules derive severity, tags and missing_info from that truth. No LLM is involved. Gender, nationality and
language never enter the rules: severity orders a queue only and is never eligibility.

Demo assumption (to be replaced by the office's table): basic monthly needs = 2,500 AED + 1,200 per extra
household member.
"""
import random
from datetime import timedelta

BASE_NEEDS_AED, PER_EXTRA_MEMBER_AED = 2500, 1200

# primary cause per subcategory (some with a choice, drawn with the request's own RNG)
CAUSE = {"rent": ["housing"], "school_fees": ["education"], "debt": ["debt"], "vehicle_repair": ["accident"],
         "job_loss": ["job_loss"], "emergency": ["fire_or_disaster", "fire_or_disaster", "death_in_family", "other"],
         "treatment": ["medical"], "medication": ["medical"], "surgery": ["medical"], "rehabilitation": ["medical"],
         "equipment": ["business_failure"], "small_business_supplies": ["business_failure"],
         "workspace": ["business_failure"], "training": ["job_loss", "other"]}
HEALTH_BY_SUB = {"treatment": ["chronic_illness", "cancer", "mental_health", "chronic_illness"],
                 "medication": ["chronic_illness", "mental_health", "pregnancy"],
                 "surgery": ["surgery_needed", "fracture", "cancer", "injury"],
                 "rehabilitation": ["fracture", "injury", "burn", "mobility_impairment", "disability"]}

TAGS = ["fracture", "burn", "injury", "chronic_illness", "cancer", "disability", "visual_impairment",
        "hearing_impairment", "mobility_impairment", "surgery_needed", "pregnancy", "mental_health",   # Health
        "medical", "accident", "job_loss", "debt", "housing", "education", "family_breakdown",
        "fire_or_disaster", "business_failure", "death_in_family",                                     # Cause
        "car_accident", "fire", "eviction", "school_fees", "loan_default", "unemployed", "divorced",
        "widowed", "single_parent", "large_family", "elderly_dependent", "child_patient"]

MISSING_TEXT = {"no_documents": "No supporting documents attached",
                "monthly_income_unknown": "Monthly income not stated",
                "deadline_unknown": "No deadline stated",
                "amount_not_stated": "Amount needed not stated in the story",
                "doc_medical_report": "Medical report missing", "doc_tenancy_contract": "Tenancy contract missing",
                "doc_school_invoice": "School fee invoice missing", "doc_termination_letter": "Termination letter missing",
                "doc_loan_letter": "Loan statement missing", "doc_repair_quote": "Repair quote missing",
                "doc_quote": "Quotation or invoice missing"}
REQUIRED_DOC = {"treatment": "doc_medical_report", "medication": "doc_medical_report", "surgery": "doc_medical_report",
                "rehabilitation": "doc_medical_report", "rent": "doc_tenancy_contract", "school_fees": "doc_school_invoice",
                "job_loss": "doc_termination_letter", "debt": "doc_loan_letter", "vehicle_repair": "doc_repair_quote",
                "equipment": "doc_quote", "small_business_supplies": "doc_quote", "training": "doc_quote",
                "workspace": "doc_quote"}

EMIRATES = [("abu_dhabi", 30, ["Khalifa City", "Mussafah", "Al Ain"]), ("dubai", 30, ["Deira", "Al Quoz", "Jebel Ali"]),
            ("sharjah", 20, ["Al Nahda", "Muwaileh"]), ("ajman", 8, ["Al Nuaimiya"]),
            ("ras_al_khaimah", 6, ["Al Nakheel"]), ("fujairah", 3, ["Dibba"]), ("umm_al_quwain", 3, ["Al Salamah"])]
SELF_EMPLOYED = {"Shopkeeper", "Fisherman", "Farmer", "Florist", "Baker", "Tailor", "Seamstress", "Calligrapher"}


def household(ref, occupation, birth_year, gender):
    """One stable household per person (own RNG), reused by all of the person's requests."""
    rng = random.Random(f"hh-{ref}")
    marital = rng.choices(["single", "married", "divorced", "widowed", "separated"], [25, 52, 12, 8, 3])[0]
    kids = 0
    if marital != "single":
        kids = rng.choices(range(0, 7), [10, 14, 22, 22, 16, 10, 6])[0]
    elif rng.random() < 0.1:
        kids = 1
    if occupation == "Student":
        emp = "student"
    elif occupation == "Homemaker":
        emp = "unemployed"
    elif occupation in SELF_EMPLOYED:
        emp = "self_employed"
    else:
        emp = "employed"
    income = {"employed": rng.randint(3500, 11000), "self_employed": rng.randint(2500, 9000)}.get(emp, 0)
    income = int(round(income, -2))
    em = rng.choices(EMIRATES, [e[1] for e in EMIRATES])[0]
    return {"marital_status": marital,
            "spouse_status": (rng.choice(["employed", "unemployed", "ill"]) if marital == "married"
                              else "abandoned" if marital == "separated" else None),
            "children_count": kids,
            "children_age_bands": sorted({rng.choice(["0-5", "6-12", "13-17"]) for _ in range(min(kids, 3))}),
            "other_dependents": ([{"kind": "elderly_parent", "count": 1}] if rng.random() < 0.15 else []),
            "monthly_expenses_aed": None, "liquid_savings_aed": int(round(rng.choice([0, 0, 500, 2000, 6000]), -2)),
            "employment_status": emp, "occupation": occupation, "monthly_income_aed": income,
            "income_frequency": "monthly" if income else "unknown",
            "housing_tenure": rng.choices(["renting", "family", "employer_provided", "owned"], [60, 20, 10, 10])[0],
            "emirate": em[0], "area": rng.choice(em[2]), "age": 2026 - birth_year}


def members(h):
    return 1 + (1 if h["marital_status"] in ("married",) else 0) + h["children_count"] + sum(
        d["count"] for d in h["other_dependents"])


def basic_needs_aed(h):
    return BASE_NEEDS_AED + PER_EXTRA_MEMBER_AED * (members(h) - 1)


def case_truth(req_key, sub, category, amount, requested_at, has_documents, hh):
    """True CaseProfile of one request, consistent with the person's household and the subcategory."""
    rng = random.Random(f"case-{req_key}")
    h = {k: (list(v) if isinstance(v, list) else v) for k, v in hh.items()}
    cause = rng.choice(CAUSE.get(sub) or ["family_breakdown" if h["marital_status"] in ("divorced", "widowed", "separated") else "other"])
    event = requested_at - timedelta(days=rng.randint(3, 60))
    t = {"cause": {"primary_cause": cause, "cause_detail": "household costs" if sub == "family_support" and cause == "other" else None,
                   "secondary_causes": [], "event_date": event.strftime("%Y-%m-%d")},
         "need": {"amount_stated_aed": amount if rng.random() < 0.85 else None, "currency": "AED",
                  "deadline_date": None, "deadline_text": None, "deadline_kind": None},
         "household": {k: h[k] for k in ("marital_status", "spouse_status", "children_count", "children_age_bands",
                                         "other_dependents", "monthly_expenses_aed", "liquid_savings_aed")},
         "employment": {"employment_status": h["employment_status"], "unemployed_since": None, "occupation": h["occupation"],
                        "employer_name": None, "monthly_income_aed": h["monthly_income_aed"],
                        "income_frequency": h["income_frequency"]},
         "health": {"conditions": [], "treatment_status": "none", "treatment_cost_aed": None},
         "finances": {"debts": [], "other_support": []},
         "housing": {"housing_tenure": h["housing_tenure"], "eviction_risk": "none", "emirate": h["emirate"], "area": h["area"]},
         "has_documents": bool(has_documents), "subcategory": sub, "category": category}
    # deadline
    def deadline(kind, text, lo, hi):
        d = requested_at + timedelta(days=rng.randint(lo, hi))
        t["need"].update(deadline_date=d.strftime("%Y-%m-%d"), deadline_text=text, deadline_kind=kind)
    if sub == "rent":
        t["housing"]["eviction_risk"] = rng.choice(["notice_received", "notice_received", "court_case", "none"])
        t["housing"]["housing_tenure"] = "renting"
        t["finances"]["debts"].append({"type": "rent_arrears", "amount_aed": amount, "currency": "AED",
                                       "months_overdue": rng.randint(1, 5), "monthly_payment_aed": None})
        if t["housing"]["eviction_risk"] != "none":
            deadline("eviction", "eviction date", 3, 40)
    elif sub == "school_fees":
        deadline("school", "school fee due date", 7, 60)
        t["finances"]["debts"].append({"type": "school_fees", "amount_aed": amount, "currency": "AED", "months_overdue": rng.randint(0, 2),
                                       "monthly_payment_aed": None})
    elif sub == "debt":
        t["finances"]["debts"].append({"type": rng.choice(["bank_loan", "personal_loan", "credit_card"]), "amount_aed": amount,
                                       "currency": "AED", "months_overdue": rng.randint(1, 8),
                                       "monthly_payment_aed": int(round(amount / rng.randint(6, 18), -1))})
        if rng.random() < 0.4:
            deadline("legal", "court hearing", 10, 60)
    elif sub == "job_loss":
        t["employment"].update(employment_status="unemployed", monthly_income_aed=0, income_frequency="unknown",
                               unemployed_since=(requested_at - timedelta(days=rng.randint(10, 120))).strftime("%Y-%m-%d"))
    elif sub == "vehicle_repair":
        t["health"]["conditions"].append({"condition": "injury", "person": "self", "work_impact": "reduced"}) if rng.random() < 0.3 else None
    elif sub == "emergency" and cause == "fire_or_disaster":
        pass
    elif sub in HEALTH_BY_SUB:
        cond = rng.choice(HEALTH_BY_SUB[sub])
        person = "child" if (h["children_count"] and rng.random() < 0.3) else rng.choice(["self", "self", "spouse", "parent"]) \
            if h["marital_status"] == "married" else rng.choice(["self", "self", "parent"])
        impact = rng.choice(["none", "reduced", "unable"]) if person == "self" else "unknown"
        t["health"]["conditions"].append({"condition": cond, "person": person, "work_impact": impact})
        t["health"].update(treatment_status={"treatment": "ongoing", "medication": "ongoing", "surgery": "planned",
                                             "rehabilitation": "ongoing"}[sub], treatment_cost_aed=amount)
        if sub == "surgery":
            deadline("medical", "surgery date", 5, 45)
        if impact == "unable":
            t["employment"].update(employment_status="unable_to_work")
    elif sub in ("equipment", "small_business_supplies", "workspace"):
        t["employment"]["employment_status"] = "self_employed"
    if cause == "other" and sub == "training":
        t["cause"]["cause_detail"] = "skills training"
    return t


def _days_to_deadline(t, requested_at):
    d = t["need"]["deadline_date"]
    if not d:
        return None
    from datetime import date
    return (date.fromisoformat(d) - requested_at.date()).days


def severity(t, requested_at):
    """max(U, V); 5 if U>=4 and V>=4. Returns (level, [reason codes]). Uses no protected attribute."""
    hh, emp, need = t["household"], t["employment"], t["need"]
    reasons = []
    days = _days_to_deadline(t, requested_at)
    u = 1
    if t["housing"]["eviction_risk"] == "evicted" or (days is not None and days <= 7 and need["deadline_kind"] in ("eviction", "medical")):
        u = 5; reasons.append("U5_deadline_within_7_days")
    elif days is not None and days <= 30:
        u = 4; reasons.append("U4_deadline_8_30_days")
    elif (days is not None and days <= 90) or t["health"]["treatment_status"] == "ongoing":
        u = 3; reasons.append("U3_deadline_31_90_days_or_ongoing_treatment")
    elif any(d["months_overdue"] for d in t["finances"]["debts"]) or emp["unemployed_since"]:
        u = 2; reasons.append("U2_arrears_or_recent_job_loss")
    else:
        reasons.append("U1_no_urgency")
    kids = hh["children_count"]
    deps = kids + sum(d["count"] for d in hh["other_dependents"]) + (1 if hh["marital_status"] == "married" else 0)
    income = emp["monthly_income_aed"] or 0
    mem = 1 + deps
    basic = BASE_NEEDS_AED + PER_EXTRA_MEMBER_AED * (mem - 1)
    ill_work = any(c["work_impact"] in ("reduced", "unable") for c in t["health"]["conditions"])
    single_parent = kids >= 2 and hh["marital_status"] in ("divorced", "widowed", "separated")
    v = 1
    if (income == 0 and deps >= 3) or income < 0.25 * basic and deps >= 1:
        v = 5; reasons.append("V5_no_or_very_low_income_with_dependents")
    elif income < basic or (deps >= 2 and income == 0) or ill_work or single_parent:
        v = 4; reasons.append("V4_income_below_basic_needs_or_illness_or_single_parent")
    elif income < 1.3 * basic or deps >= 1:
        v = 3; reasons.append("V3_no_margin_or_dependents")
    elif income < 2 * basic or hh["liquid_savings_aed"] == 0:
        v = 2; reasons.append("V2_small_margin")
    else:
        reasons.append("V1_stable")
    level = 5 if (u >= 4 and v >= 4) else max(u, v)
    return level, reasons


def tags(t):
    """Controlled vocabulary tags derived from the truth profile (never from gender, nationality or language)."""
    out = set()
    c, hh, h = t["cause"]["primary_cause"], t["household"], t["health"]
    if c in TAGS:
        out.add(c)
    for cond in h["conditions"]:
        if cond["condition"] in TAGS:
            out.add(cond["condition"])
        if cond["person"] == "child":
            out.add("child_patient")
    if c == "accident" and t["subcategory"] == "vehicle_repair":
        out.add("car_accident")
    if c == "fire_or_disaster":
        out.add("fire")
    if t["housing"]["eviction_risk"] in ("notice_received", "court_case", "evicted"):
        out.add("eviction")
    if t["subcategory"] == "school_fees":
        out.add("school_fees")
    if any(d["type"] in ("bank_loan", "personal_loan", "credit_card") and d["months_overdue"] for d in t["finances"]["debts"]):
        out.add("loan_default")
    if t["employment"]["employment_status"] == "unemployed" and t["employment"]["unemployed_since"]:
        out.add("unemployed")
    if hh["marital_status"] in ("divorced", "widowed"):
        out.add(hh["marital_status"])
    if hh["children_count"] >= 1 and hh["marital_status"] in ("divorced", "widowed", "separated"):
        out.add("single_parent")
    if hh["children_count"] >= 4:
        out.add("large_family")
    if any(d["kind"] == "elderly_parent" for d in hh["other_dependents"]):
        out.add("elderly_dependent")
    return sorted(out)


def missing_info(t, attached_docs):
    """Codes (text from MISSING_TEXT) generated from nulls and the documents the category needs."""
    out = []
    if not attached_docs and not t["has_documents"]:
        out.append("no_documents")
        if t["subcategory"] in REQUIRED_DOC:
            out.append(REQUIRED_DOC[t["subcategory"]])
    if not t["employment"]["monthly_income_aed"] and t["employment"]["employment_status"] not in ("unemployed", "student", "unable_to_work"):
        out.append("monthly_income_unknown")
    if t["need"]["deadline_kind"] is None and t["subcategory"] in ("rent", "school_fees", "surgery"):
        out.append("deadline_unknown")
    if t["need"]["amount_stated_aed"] is None:
        out.append("amount_not_stated")
    return out
