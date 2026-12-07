#!/usr/bin/env python3
"""Deterministic synthetic dataset (seed 42, UUIDv5) for People Assistance.

Writes people.csv, budgets.csv, purchases.csv, refunds.csv (default dir: data/).
Fictional data only. Timestamps are Dubai local time `YYYY-MM-DD HH:MM:SS`
(no offset). Money is whole AED. CSVs link by `person_reference` and
`purchase_reference`.

Ported from the original synthetic-data draft with the 7 fixes from START_HERE step 1,
plus one deterministic fixture (see RECENT_FIXTURE) so a non-P001..P006 person
always has 3+ requests in the last 30 days.
"""
import csv, json, os, random, sys, uuid
from datetime import datetime, timedelta

NS = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")
START = datetime(2021, 12, 8)                     # all datetimes are naive Dubai local
CUTOFF = datetime(2026, 12, 7, 23, 59, 59)        # as_of
OUT = "data"
FIXTURES = ("P001", "P002", "P003", "P004", "P005", "P006")

def uid(s):  return str(uuid.uuid5(NS, s))
def ts(d):   return d.strftime("%Y-%m-%d %H:%M:%S") if d else ""
def reg_date(s): return datetime.fromisoformat(s)
def dt(s, h=9):  return datetime.fromisoformat(f"{s} {h:02d}:00:00")

CATS = ["cash", "medical", "office"]
SUBCAT = {
    "cash":    ["family_support", "rent", "school_fees", "debt", "emergency"],
    "medical": ["treatment", "medication", "surgery", "rehabilitation"],
    "office":    ["equipment", "small_business_supplies", "training", "workspace"],
}
RANGE = {"cash": (500, 50000), "medical": (1000, 150000), "office": (1000, 75000)}
DESC = {
 "family_support":"Monthly family support for household expenses",
 "rent":"Assistance with residential rent arrears",
 "school_fees":"School tuition support for children",
 "debt":"Support to settle an outstanding debt",
 "emergency":"Urgent emergency family expense",
 "treatment":"Ongoing medical treatment expenses",
 "medication":"Prescription medication costs",
 "surgery":"Surgical procedure expenses",
 "rehabilitation":"Post-treatment rehabilitation support",
 "equipment":"Work equipment purchase",
 "small_business_supplies":"Small business supplies restock",
 "training":"Vocational training course fees",
 "workspace":"Workspace rental support",
}

# ref, name_en, name_ar, occupation, registered, archetype
PEOPLE = [
 ("P001","Ahmed Al Mansoori","أحمد المنصوري","Driver","2024-03-15","occasional"),
 ("P002","Fatima Al Zaabi","فاطمة الزعابي","Tailor","2023-06-01","occasional"),
 ("P003","Mohammed Al Balushi","محمد البلوشي","Mechanic","2022-01-10","occasional"),
 ("P004","Aisha Al Nuaimi","عائشة النعيمي","Teacher","2024-09-20","occasional"),
 ("P005","Sara Al Hashimi","سارة الهاشمي","Nurse","2023-02-14","occasional"),
 ("P006","Sara Al Hashimi","سارة الهاشمي","Clerk","2023-08-30","occasional"),
 ("P007","Khalid Al Suwaidi","خالد السويدي","Electrician","2022-05-05","occasional"),
 ("P008","Mariam Al Kaabi","مريم الكعبي","Homemaker","2023-11-11","occasional"),
 ("P009","Yousef Al Rumaithi","يوسف الرميثي","Shopkeeper","2024-01-25","occasional"),
 ("P010","Noura Al Shamsi","نورة الشامسي","Receptionist","2022-09-09","occasional"),
 ("P011","Omar Al Falasi","عمر الفلاسي","Plumber","2025-02-18","occasional"),
 ("P012","Hessa Al Marri","حصة المري","Seamstress","2023-04-22","occasional"),
 ("P013","Rashid Al Ketbi","راشد الكتبي","Security Guard","2022-07-14","occasional"),
 ("P014","Latifa Al Muhairi","لطيفة المهيري","Cleaner","2024-06-06","occasional"),
 ("P015","Saeed Al Dhaheri","سعيد الظاهري","Farmer","2023-09-12","occasional"),
 ("P016","Salama Al Ameri","سلامة العامري","Cook","2022-03-30","occasional"),
 ("P017","Hamad Al Mansoori","حمد المنصوري","Porter","2024-11-02","occasional"),
 ("P018","Maitha Al Ali","ميثاء العلي","Student","2025-01-20","occasional"),
 ("P019","Ali Al Hammadi","علي الحمادي","Taxi Driver","2023-01-05","occasional"),
 ("P020","Shamma Al Qubaisi","شماء القبيسي","Calligrapher","2022-11-17","occasional"),
 ("P021","Juma Al Bloushi","جمعة البلوشي","Fisherman","2024-04-09","occasional"),
 ("P022","Amna Al Zaabi","آمنة الزعابي","Baker","2023-07-21","occasional"),
 ("P023","Sultan Al Neyadi","سلطان النيادي","Technician","2022-08-08","occasional"),
 ("P024","Reem Al Suwaidi","ريم السويدي","Designer","2024-12-01","occasional"),
 ("P025","Majid Al Kaabi","ماجد الكعبي","Courier","2023-03-16","occasional"),
 ("P026","Hind Al Rumaithi","هند الرميثي","Caregiver","2022-10-10","occasional"),
 ("P027","Faisal Al Shamsi","فيصل الشامسي","Welder","2025-03-03","occasional"),
 ("P028","Mouza Al Falasi","موزة الفلاسي","Librarian","2023-12-12","occasional"),
 ("P029","Nasser Al Marri","ناصر المري","Painter","2022-06-18","occasional"),
 ("P030","Alia Al Ketbi","علياء الكتبي","Florist","2024-08-25","occasional"),
 ("P031","Ibrahim Al Muhairi","إبراهيم المهيري","Teacher","2022-02-02","periodic"),
 ("P032","Khadija Al Dhaheri","خديجة الظاهري","Tailor","2023-05-19","periodic"),
 ("P033","Saif Al Ameri","سيف العامري","Mechanic","2024-07-07","periodic"),
 ("P034","Moza Al Mansoori","موزة المنصوري","Nurse","2022-12-24","periodic"),
 ("P035","Adel Al Ali","عادل العلي","Driver","2023-08-14","periodic"),
 ("P036","Asma Al Hammadi","أسماء الحمادي","Accountant","2024-10-30","periodic"),
 ("P037","Tariq Al Qubaisi","طارق القبيسي","Engineer","2022-04-04","periodic"),
 ("P038","Latifa Al Bloushi","لطيفة البلوشي","Homemaker","2023-10-10","periodic"),
 ("P039","Saeed Al Neyadi","سعيد النيادي","Electrician","2024-02-28","periodic"),
 ("P040","Fatima Al Suwaidi","فاطمة السويدي","Seamstress","2022-09-15","periodic"),
 ("P041","Khalifa Al Kaabi","خليفة الكعبي","Shopkeeper","2023-06-30","periodic"),
 ("P042","Amal Al Rumaithi","أمل الرميثي","Teacher","2024-12-15","periodic"),
 ("P043","Yousef Al Shamsi","يوسف الشامسي","Farmer","2022-07-27","periodic"),
 ("P044","Noura Al Falasi","نورة الفلاسي","Cleaner","2023-11-23","periodic"),
 ("P045","Omar Al Marri","عمر المري","Security Guard","2024-03-09","periodic"),
 ("P046","Hessa Al Ketbi","حصة الكتبي","Cook","2022-08-19","periodic"),
 ("P047","Rashid Al Muhairi","راشد المهيري","Porter","2023-02-06","periodic"),
 ("P048","Maitha Al Dhaheri","ميثاء الظاهري","Clerk","2024-05-12","periodic"),
 ("P049","Ali Al Ameri","علي العامري","Technician","2022-10-21","periodic"),
 ("P050","Shamma Al Ali","شماء العلي","Receptionist","2023-07-04","periodic"),
 ("P051","Hamad Al Hammadi","حمد الحمادي","Driver","2022-01-15","recurring"),
 ("P052","Amna Al Qubaisi","آمنة القبيسي","Homemaker","2023-03-27","recurring"),
 ("P053","Juma Al Bloushi","جمعة البلوشي","Fisherman","2024-06-11","recurring"),
 ("P054","Reem Al Neyadi","ريم النيادي","Nurse","2022-11-08","recurring"),
 ("P055","Majid Al Suwaidi","ماجد السويدي","Electrician","2023-09-03","recurring"),
 ("P056","Hind Al Kaabi","هند الكعبي","Teacher","2024-04-17","recurring"),
 ("P057","Faisal Al Rumaithi","فيصل الرميثي","Mechanic","2022-12-07","recurring"),
 ("P058","Mouza Al Shamsi","موزة الشامسي","Baker","2023-05-25","recurring"),
 ("P059","Nasser Al Falasi","ناصر الفلاسي","Courier","2024-08-08","recurring"),
 ("P060","Alia Al Marri","علياء المري","Cleaner","2022-09-29","recurring"),
 ("P061","Ibrahim Al Ketbi","إبراهيم الكتبي","Welder","2023-12-02","recurring"),
 ("P062","Khadija Al Muhairi","خديجة المهيري","Tailor","2024-01-19","recurring"),
 ("P063","Saif Al Dhaheri","سيف الظاهري","Painter","2022-06-06","recurring"),
 ("P064","Moza Al Ameri","موزة العامري","Florist","2023-10-16","recurring"),
 ("P065","Adel Al Ali","عادل العلي","Shopkeeper","2024-11-27","recurring"),
 ("P066","Sultan Al Mansoori","سلطان المنصوري","Driver","2022-03-14","emergency"),
 ("P067","Asma Al Hammadi","أسماء الحمادي","Teacher","2023-07-08","emergency"),
 ("P068","Tariq Al Qubaisi","طارق القبيسي","Engineer","2024-09-21","emergency"),
 ("P069","Latifa Al Bloushi","لطيفة البلوشي","Nurse","2022-05-11","emergency"),
 ("P070","Saeed Al Neyadi","سعيد النيادي","Mechanic","2023-11-05","emergency"),
 ("P071","Fatima Al Suwaidi","فاطمة السويدي","Homemaker","2024-12-19","emergency"),
 ("P072","Khalifa Al Kaabi","خليفة الكعبي","Farmer","2022-08-23","emergency"),
 ("P073","Amal Al Rumaithi","أمل الرميثي","Cleaner","2023-02-17","emergency"),
 ("P074","Yousef Al Shamsi","يوسف الشامسي","Security Guard","2024-06-28","emergency"),
 ("P075","Noura Al Falasi","نورة الفلاسي","Cook","2022-10-04","emergency"),
 ("P076","Omar Al Marri","عمر المري","Porter","2022-04-20","increasing"),
 ("P077","Hessa Al Ketbi","حصة الكتبي","Clerk","2023-08-05","increasing"),
 ("P078","Rashid Al Muhairi","راشد المهيري","Technician","2024-02-11","increasing"),
 ("P079","Maitha Al Dhaheri","ميثاء الظاهري","Receptionist","2022-12-30","increasing"),
 ("P080","Ali Al Ameri","علي العامري","Driver","2023-06-14","increasing"),
]
PERSON_BY_REF = {p[0]: p for p in PEOPLE}
BUDGETS = {  # (year,category) -> allocated
 ("2021","cash"):2000000,("2021","medical"):3000000,("2021","office"):1500000,
 ("2022","cash"):2200000,("2022","medical"):3300000,("2022","office"):1600000,
 ("2023","cash"):2400000,("2023","medical"):3600000,("2023","office"):1700000,
 ("2024","cash"):2600000,("2024","medical"):4000000,("2024","office"):1800000,
 ("2025","cash"):2800000,("2025","medical"):4400000,("2025","office"):1900000,
 ("2026","cash"):3000000,("2026","medical"):4800000,("2026","office"):2000000,
}
BID = {(y,c): uid(f"budget-{y}-{c}") for (y,c) in BUDGETS}

# ---------- helpers ----------
SEQ = {}   # per-person request sequence (fix 5)

def next_ref(person):
    SEQ[person] = SEQ.get(person, 0) + 1
    return f"PRQ-{person}-{SEQ[person]:04d}"

def within(d, lo, hi):
    return max(lo, min(hi, d))

def rand_dt(lo, hi):
    span = int((hi - lo).total_seconds())
    return lo + timedelta(seconds=random.randint(0, span))

def pick_cat(pref):
    return random.choices(CATS, weights=pref, k=1)[0]

def make_status_row(ref, when, cat, trend):
    """Build one purchase dict with coherent amount/status/chronology."""
    lo, hi = RANGE[cat]
    requested = int(round(random.uniform(lo, min(hi, lo * 10)) * trend / 10) * 10)
    requested = max(lo, min(hi, requested))
    r = random.random()
    row = dict(person=ref, category=cat, subcategory=random.choice(SUBCAT[cat]),
               requested=requested, approved=0, paid=0, status="pending",
               requested_at=when, decided_at=None, paid_at=None, decision_note="",
               has_documents=int(random.random() > 0.25))
    if r < 0.15:                       # pending (some older than 30d)
        return row
    decided = when + timedelta(days=random.randint(1, 25))
    if decided > CUTOFF:               # no clamping: a decision after the cutoff has not happened yet
        return row                     # stays pending, undecided
    row["decided_at"] = decided
    if r < 0.25:
        row["status"] = "rejected"
        row["decision_note"] = "Application did not meet criteria"
        return row
    if r < 0.30:
        row["status"] = "cancelled"
        row["decision_note"] = "Cancelled by applicant"
        return row
    approved = int(requested * random.uniform(0.6, 1.0))
    approved = max(lo // 2, min(requested, round(approved / 10) * 10))
    row["approved"] = approved
    # fix 4: status is set explicitly for every approved row
    row["status"] = "approved"             # partial = derived flag (0 < approved < requested)
    if r < 0.40:                       # approved, unpaid
        return row
    paid = decided + timedelta(days=random.randint(1, 20))
    if paid > CUTOFF:
        return row                     # payment not yet made: stays approved, unpaid
    row["paid_at"] = paid
    row["paid"] = approved
    row["status"] = "paid"
    return row

# ---------- fixtures ----------
def fixture_rows():
    rows, refunds = [], []
    def add(person, cat, sub, req, appr, paid, status, req_d, dec_d, paid_d, note="", docs=1):
        ref_id = next_ref(person)
        rows.append(dict(reference=ref_id, person=person, category=cat, subcategory=sub,
            description=DESC[sub], requested=req, approved=appr, paid=paid, status=status,
            requested_at=req_d, decided_at=dec_d, paid_at=paid_d, decision_note=note,
            has_documents=docs))
        return ref_id
    # --- P001: exactly 9 paid, 3 in 2025 / 6 in 2026 ---
    p1 = [
     ("cash","rent",3500,3000,3000,"2025-01-10","2025-01-20","2025-02-01"),
     ("office","equipment",6000,5000,5000,"2025-04-05","2025-04-15","2025-05-01"),
     ("medical","treatment",7500,7000,7000,"2025-10-25","2025-11-05","2025-11-20"),
     ("cash","family_support",3000,2500,2500,"2025-12-20","2026-01-05","2026-01-15"),
     ("medical","medication",5000,5000,5000,"2026-02-01","2026-02-20","2026-03-01"),
     ("cash","school_fees",2000,1500,1500,"2026-02-10","2026-02-25","2026-03-01"),
     ("office","small_business_supplies",8000,6000,6000,"2026-05-15","2026-06-01","2026-06-15"),  # PARTIAL
     ("medical","rehabilitation",15000,14000,14000,"2026-10-20","2026-11-01","2026-11-15"),
     ("cash","emergency",3500,3000,3000,"2026-11-10","2026-11-25","2026-12-01"),
    ]
    for cat, sub, req, appr, paid, rd, dd, pd in p1:
        add("P001", cat, sub, req, appr, paid, "paid", dt(rd, 10), dt(dd, 10), dt(pd, 10))
    add("P001","cash","rent",4000,0,0,"pending", dt("2026-11-01"), None, None, "Awaiting review")
    add("P001","medical","surgery",25000,0,0,"rejected",            # fix 3: 25000
        dt("2026-07-01"), dt("2026-07-10"), None, "Outside scope")
    add("P001","office","workspace",12000,0,0,"cancelled", dt("2026-04-01"), None, None, "Withdrawn")
    # P001 refunds: two on the 2026-06-15 partial grant (total 750)
    grant = "PRQ-P001-0007"
    refunds.append(dict(purchase_ref=grant, amount=500, reason="Vendor price reduction",
                        refunded_at=dt("2026-07-01", 10)))
    refunds.append(dict(purchase_ref=grant, amount=250, reason="Partial service not delivered",
                        refunded_at=dt("2026-08-15", 10)))

    # --- P002: exactly one paid grant in 2026 ---
    add("P002","medical","medication",8000,8000,8000,"paid", dt("2026-04-01"), dt("2026-04-05"), dt("2026-04-10"))
    add("P002","cash","rent",5000,0,0,"rejected", dt("2026-05-01"), dt("2026-05-06"), None)
    # --- P003: past paid history, none in 2026 ---
    for y, d in [(2022,"2022-05-10"),(2023,"2023-08-15"),(2024,"2024-11-20")]:
        add("P003","cash","family_support",3000,3000,3000,"paid",
            dt(f"{y}-03-01"), dt(f"{y}-03-10"), dt(d))
    add("P003","medical","treatment",6000,0,0,"rejected", dt("2026-02-01"), dt("2026-02-09"), None)
    # --- P004: requests, zero lifetime paid ---
    add("P004","cash","rent",4000,0,0,"rejected", dt("2025-06-01"), dt("2025-06-08"), None)
    add("P004","office","equipment",9000,0,0,"cancelled", dt("2025-09-01"), None, None)
    add("P004","medical","medication",3000,0,0,"pending", dt("2026-10-15"), None, None)
    # --- P005 / P006: identical names, distinct histories ---
    add("P005","cash","school_fees",7000,7000,7000,"paid", dt("2025-09-01"), dt("2025-09-05"), dt("2025-09-10"))
    add("P005","medical","treatment",12000,10000,10000,"paid", dt("2026-03-01"), dt("2026-03-08"), dt("2026-03-15"))
    add("P006","office","training",4000,4000,4000,"paid", dt("2024-11-01"), dt("2024-11-06"), dt("2024-11-12"))
    add("P006","cash","debt",15000,0,0,"rejected", dt("2026-06-01"), dt("2026-06-09"), None)
    return rows, refunds

# Deterministic "recent burst": P051 (recurring bulk person) files three requests in the
# last 30 days, so "requests in the last 30 days" has a multi-request person that is
# not one of the P001..P006 fixtures. Added only if the random data has no such person.
RECENT_FIXTURE = [("P051", "cash", "family_support", 2500, "2026-11-12"),
                  ("P051", "medical", "medication", 1800, "2026-11-25"),
                  ("P051", "cash", "emergency", 3000, "2026-12-03")]

# Deterministic positive case for "at least 2 paid grants this year with an average gap under
# 14 days": P007 (a bulk person with no other grants this year) is paid on 2026-10-05, 2026-10-12 and 2026-10-22 (gaps 7 and
# 10, average 8.5). Added after the refunds are drawn so no other generated row changes.
# (category, subcategory, amount, requested, decided, paid)
GAP_FIXTURE = [("P007", "cash", "family_support", 2000, "2026-09-25", "2026-10-01", "2026-10-05"),
               ("P007", "medical", "medication", 1500, "2026-09-30", "2026-10-06", "2026-10-12"),
               ("P007", "cash", "rent", 2500, "2026-10-08", "2026-10-15", "2026-10-22")]


def gap_fixture_rows():
    out = []
    for person, cat, sub, amt, req, dec, paid in GAP_FIXTURE:
        out.append(dict(reference=next_ref(person), person=person, category=cat, subcategory=sub,
            description=DESC[sub], requested=amt, approved=amt, paid=amt, status="paid",
            requested_at=dt(req, 9), decided_at=dt(dec, 9), paid_at=dt(paid, 9), decision_note="",
            has_documents=1))
    return out


# ---------- bulk generation ----------
def bulk_rows():
    rows = []
    last = CUTOFF - timedelta(days=2)                 # fix 2: was cutoff - 30 days
    for ref, name_en, name_ar, occ, reg_s, arch in PEOPLE:
        if ref in FIXTURES:
            continue
        reg = reg_date(reg_s)
        pref = random.choice([[0.7,0.2,0.1],[0.4,0.4,0.2],[0.3,0.3,0.4],[0.2,0.5,0.3]])
        trend = 1.0
        if arch == "emergency":
            for _ in range(random.randint(1, 3)):
                d = rand_dt(max(reg, START), last)
                rows.append(_finish(ref, d, pick_cat([0.2,0.7,0.1]), trend * random.uniform(1.5, 3.0)))
            continue
        for year in range(reg.year, 2027):
            lo = max(reg, START, datetime(year, 1, 1))
            hi = min(last, datetime(year, 12, 31, 23, 59, 59))
            if lo > hi:
                continue
            if arch == "occasional":   n = random.choice([0, 1, 1, 2])
            elif arch == "periodic":   n = random.randint(3, 5)
            elif arch == "recurring":  n = random.randint(6, 12)
            elif arch == "increasing":
                n = max(1, int(2 + ((year - 2021) / 5) * 11) + random.randint(-1, 1))
            else: n = 1
            for _ in range(n):
                d = rand_dt(lo, hi)
                if arch == "increasing":
                    trend = 1.0 + (year - 2021) * 0.25
                rows.append(_finish(ref, d, pick_cat(pref), trend))
    return rows

def _finish(ref, when, cat, trend):
    r = make_status_row(ref, when, cat, trend)
    r["description"] = DESC[r["subcategory"]]
    r["reference"] = next_ref(ref)                     # fix 5: sequence, no collisions
    return r

def recent_burst_count(rows):
    lo = datetime(2026, 11, 8)                         # last 30 calendar days incl. as_of day
    n = {}
    for r in rows:
        if r["requested_at"] >= lo and r["person"] not in FIXTURES:
            n[r["person"]] = n.get(r["person"], 0) + 1
    return n

def recent_fixture_rows():
    out = []
    for person, cat, sub, amt, d in RECENT_FIXTURE:
        out.append(dict(reference=next_ref(person), person=person, category=cat, subcategory=sub,
            description=DESC[sub], requested=amt, approved=0, paid=0, status="pending",
            requested_at=dt(d, 11), decided_at=None, paid_at=None, decision_note="",
            has_documents=1))
    return out

# ---------- refunds for bulk (occasional, on paid grants) ----------
def bulk_refunds(rows):
    out = []
    paid = [r for r in rows if r["status"] == "paid" and r["paid"] > 0 and r["paid_at"]
            and r["person"] not in FIXTURES]          # fix 6: no refunds on any fixture
    for r in random.sample(paid, k=min(40, len(paid))):
        remaining = r["paid"]
        lo = r["paid_at"] + timedelta(days=1)
        if lo > CUTOFF:                                # fix 7: empty date range -> skip
            continue
        for _ in range(random.choice([1, 1, 2])):
            if remaining <= 0:
                break
            amt = int(round(random.uniform(50, max(50, remaining * 0.3)) / 10) * 10)
            amt = max(50, min(amt, remaining))
            out.append(dict(purchase_ref=r["reference"], amount=amt,
                reason=random.choice(["Vendor refund", "Overpayment returned", "Cancelled service"]),
                refunded_at=rand_dt(lo, CUTOFF)))
            remaining -= amt
    return out

# ---------- write ----------
def _write(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)

OFFICERS = ["Khalid Abdulla", "Maryam Al Hosani", "Omar Bin Yousef", "Aisha Al Dhaheri"]   # created_by
APPROVERS = ["Sheikh Office Manager Hamdan Al Nahyan", "Office Manager Salem Al Ketbi"]   # decided_by
NATIONALITIES = [("UAE", 55), ("Egypt", 10), ("Pakistan", 8), ("India", 8), ("Yemen", 6),
                 ("Jordan", 5), ("Sudan", 4), ("Philippines", 4)]
FEMALE_FIRST = {"Fatima", "Aisha", "Sara", "Mariam", "Noura", "Hessa", "Latifa", "Salama", "Maitha",
                "Shamma", "Amna", "Reem", "Hind", "Mouza", "Alia", "Moza", "Khadija", "Asma", "Amal"}


def person_profile(ref, name_en):
    """Fake, deterministic: gender from the first name, nationality mix, Emirates ID 784-YYYY-NNNNNNN-C
    (YYYY = plausible birth year). Own RNG per person, so the main random stream is untouched."""
    rng = random.Random(f"profile-{ref}")
    nat = rng.choices([n for n, _ in NATIONALITIES], weights=[w for _, w in NATIONALITIES], k=1)[0]
    digits = f"784{rng.randint(1960, 2003)}{rng.randint(0, 9999999):07d}"
    check = sum(int(d) * (1 + i % 3) for i, d in enumerate(digits)) % 10
    eid = f"784-{digits[3:7]}-{digits[7:]}-{check}"
    return ("female" if name_en.split()[0] in FEMALE_FIRST else "male"), nat, eid


def finalize(all_rows, refunds):
    """Post-pass with its own RNGs: on_hold, request references, officers, vouchers."""
    rng = random.Random(99)
    for r in all_rows:   # ~5% of undecided bulk requests are on hold (fixtures stay as written)
        if r["status"] == "pending" and r["person"] not in FIXTURES and rng.random() < 0.05:
            r["status"] = "on_hold"
    order = sorted(all_rows, key=lambda r: (r["requested_at"], r["reference"]))
    newref = {}
    for n, r in enumerate(order, 1):
        newref[r["reference"]] = f"AssistanceReq/{r['requested_at']:%Y/%m}/{n:04d}"
    vouchers = {}
    for r in sorted((r for r in all_rows if r["paid_at"]), key=lambda r: (r["paid_at"], r["reference"])):
        ym = f"{r['paid_at']:%Y%m}"
        vouchers[ym] = vouchers.get(ym, 0) + 1
        r["payment_voucher"] = f"PV/{ym}/{vouchers[ym]:03d}"
    for r in all_rows:
        pr = random.Random(f"req-{r['reference']}")
        r["created_by"] = pr.choice(OFFICERS)
        r["decided_by"] = pr.choice(APPROVERS) if r["decided_at"] else ""
        r.setdefault("payment_voucher", "")
    for x in refunds:
        x["purchase_ref"] = newref[x["purchase_ref"]]
    for r in all_rows:
        r["reference"] = newref[r["reference"]]
    return order, refunds


def generate(out_dir=OUT, briefs_dir=None):
    random.seed(42)
    SEQ.clear()
    os.makedirs(out_dir, exist_ok=True)
    fx, fx_refunds = fixture_rows()
    bulk = bulk_rows()
    if not any(c >= 3 for c in recent_burst_count(bulk).values()):
        bulk += recent_fixture_rows()
    all_rows = fx + bulk
    refunds = fx_refunds + bulk_refunds(all_rows)
    all_rows += gap_fixture_rows()
    all_rows, refunds = finalize(all_rows, refunds)
    people_info = []
    for ref, en, ar, occ, reg, arch in PEOPLE:
        gender, nat, eid = person_profile(ref, en)
        people_info.append({"ref": ref, "occupation": occ, "gender": gender, "birth_year": int(eid.split("-")[1])})
    from enrich_cases import enrich, make_briefs
    for r in all_rows:
        r["id"] = uid(f"purchase-{r['reference']}")
    extra = enrich(all_rows, people_info)

    _write(f"{out_dir}/people.csv",
           ["id", "reference", "name_en", "name_ar", "occupation", "registered_at", "notes",
            "gender", "nationality", "emirates_id", "photo_url"],
           [[uid(f"person-{ref}"), ref, en, ar, occ, reg, f"archetype:{arch}",
             *person_profile(ref, en), ""] for ref, en, ar, occ, reg, arch in PEOPLE])
    _write(f"{out_dir}/budgets.csv", ["id", "year", "category", "allocated_amount"],
           [[BID[(y, c)], y, c, amt] for (y, c), amt in BUDGETS.items()])
    _write(f"{out_dir}/purchases.csv",
           ["id", "reference", "person_reference", "budget_id", "category", "subcategory",
            "description", "requested_amount", "approved_amount", "paid_amount", "status",
            "requested_at", "decided_at", "paid_at", "decision_note", "has_documents",
            "created_by", "decided_by", "payment_voucher", "story"],
           [[uid(f"purchase-{r['reference']}"), r["reference"], r["person"],
             BID[(str(r["requested_at"].year), r["category"])], r["category"], r["subcategory"],
             r["description"], r["requested"], r["approved"], r["paid"], r["status"],
             ts(r["requested_at"]), ts(r["decided_at"]), ts(r["paid_at"]),
             r["decision_note"], r["has_documents"], r["created_by"], r["decided_by"],
             r["payment_voucher"], r["story"]] for r in all_rows])
    _write(f"{out_dir}/refunds.csv",
           ["id", "purchase_reference", "amount", "reason", "refunded_at"],
           [[uid(f"refund-{i}-{x['purchase_ref']}"), x["purchase_ref"], x["amount"],
             x["reason"], ts(x["refunded_at"])] for i, x in enumerate(refunds, 1)])
    _write(f"{out_dir}/person_profiles.csv", ["person_reference", "profile_json"],
           [[ref, json.dumps(h, ensure_ascii=False, sort_keys=True)] for ref, h in extra["households"].items()])
    _write(f"{out_dir}/case_truth.csv", ["purchase_reference", "severity", "severity_reasons_json", "missing_info_json", "profile_json"],
           [[ref, extra["severities"][ref][0], json.dumps(extra["severities"][ref][1]), json.dumps(extra["missing"][ref]),
             json.dumps(t, ensure_ascii=False, sort_keys=True)] for ref, t in sorted(extra["truths"].items())])
    _write(f"{out_dir}/request_tags.csv", ["purchase_reference", "tag"], extra["tags"])
    _write(f"{out_dir}/attachments.csv", ["id", "purchase_reference", "kind", "path", "caption"],
           [[a["id"], a["reference"], a["kind"], a["path"], a["caption"]] for a in extra["attachments"]])
    if briefs_dir is not None:     # story briefs for the story writer (seed/story_briefs.jsonl)
        briefs = make_briefs(all_rows, extra["truths"], extra["att_by_ref"])
        os.makedirs(briefs_dir, exist_ok=True)
        with open(f"{briefs_dir}/story_briefs.jsonl", "w", encoding="utf-8") as f:
            for b in briefs:
                f.write(json.dumps(b, ensure_ascii=False, sort_keys=True) + "\n")
    assert 1000 <= len(all_rows) <= 2000, f"purchase count {len(all_rows)}"
    return len(PEOPLE), len(all_rows), len(refunds)

if __name__ == "__main__":
    people, purchases, refunds = generate(sys.argv[1] if len(sys.argv) > 1 else OUT,
                                          briefs_dir=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seed")
                                          if len(sys.argv) <= 1 else None)
    print(f"people={people} purchases={purchases} refunds={refunds}")
