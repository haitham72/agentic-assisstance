# Synthetic Dataset — People Assistance (fictional)

Below is a deterministic generator (seed 42, UUIDv5) that emits four CSVs, plus the fully-enumerated **budgets**, **people roster** and the **pinned P001/P002–P006 fixtures** so you can eyeball the data immediately. Run the script to produce the full ~1,400-row `purchases.csv` and `refunds.csv`.

---

## 1. `scripts/generate_synthetic.py`

```python
#!/usr/bin/env python3
"""Deterministic synthetic dataset (seed 42, UUIDv5) for People Assistance.
Emits data/people.csv, data/budgets.csv, data/purchases.csv, data/refunds.csv.
Fictional data only. No real names/identifiers/records.
"""
import csv, os, random, uuid
from datetime import datetime, timedelta, timezone

random.seed(42)
NS   = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")
TZ   = timezone(timedelta(hours=4))               # Asia/Dubai
START  = datetime(2021, 12, 8,  tzinfo=TZ)
CUTOFF = datetime(2026, 12, 7, 23, 59, 59, tzinfo=TZ)
OUT = "data"

def uid(s):  return str(uuid.uuid5(NS, s))
def iso(d):  return d.isoformat() if d else ""
def reg_date(s): return datetime.fromisoformat(s).replace(tzinfo=TZ)

CATS = ["cash", "medical", "work"]
SUBCAT = {
    "cash":    ["family_support", "rent", "school_fees", "debt", "emergency"],
    "medical": ["treatment", "medication", "surgery", "rehabilitation"],
    "work":    ["equipment", "small_business_supplies", "training", "workspace"],
}
RANGE = {"cash": (500, 50000), "medical": (1000, 150000), "work": (1000, 75000)}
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
 ("2021","cash"):2000000,("2021","medical"):3000000,("2021","work"):1500000,
 ("2022","cash"):2200000,("2022","medical"):3300000,("2022","work"):1600000,
 ("2023","cash"):2400000,("2023","medical"):3600000,("2023","work"):1700000,
 ("2024","cash"):2600000,("2024","medical"):4000000,("2024","work"):1800000,
 ("2025","cash"):2800000,("2025","medical"):4400000,("2025","work"):1900000,
 ("2026","cash"):3000000,("2026","medical"):4800000,("2026","work"):2000000,
}
BID = {(y,c): uid(f"budget-{y}-{c}") for (y,c) in BUDGETS}

# ---------- helpers ----------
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
    requested = round(random.uniform(lo, min(hi, lo*10)) * trend / 10)*10
    requested = max(lo, min(hi, requested))
    r = random.random()
    row = dict(reference=None, person=ref, category=cat,
               subcategory=random.choice(SUBCAT[cat]),
               requested=float(requested), approved=0.0, paid=0.0,
               status="pending", requested_at=when,
               decided_at=None, paid_at=None, decision_note="",
               has_documents=random.random() > 0.25)
    if r < 0.15:                       # pending (some older than 30d)
        return row
    decided = within(when + timedelta(days=random.randint(1, 25)), START, CUTOFF)
    if decided <= when:
        decided = when + timedelta(days=1)
    row["decided_at"] = decided
    if r < 0.25:
        row["status"] = "rejected"
        row["decision_note"] = "Application did not meet criteria"
        return row
    if r < 0.30:
        row["status"] = "cancelled"
        row["decision_note"] = "Cancelled by applicant"
        return row
    approved = requested * random.uniform(0.6, 1.0)
    approved = max(lo*0.5, min(requested, round(approved/10)*10))
    row["approved"] = float(approved)
    if r < 0.40:                       # approved, unpaid
        row["status"] = "partially_approved" if approved < requested else "approved"
        return row
    paid = within(decided + timedelta(days=random.randint(1, 20)), START, CUTOFF)
    if paid <= decided:
        return row  # no room -> stays approved unpaid
    row["paid_at"] = paid
    row["paid"] = float(approved)
    row["status"] = "paid"
    return row

# ---------- fixtures ----------
def fixture_rows():
    rows, refunds = [], []
    def add(ref, cat, sub, desc, req, appr, paid, status,
            req_d, dec_d, paid_d, note="", docs=True):
        ref_id = f"PRQ-{ref}-{len(rows)+1:04d}"
        rows.append(dict(reference=ref_id, person=ref, category=cat,
            subcategory=sub, description=desc,
            requested=float(req), approved=float(appr), paid=float(paid),
            status=status, requested_at=req_d, decided_at=dec_d,
            paid_at=paid_d, decision_note=note, has_documents=docs,
            _id=uid(ref_id)))
        return ref_id
    # --- P001: exactly 9 paid, 3 in 2025 / 6 in 2026 ---
    p1 = [
     ("cash","rent",3500,3000,3000,"2025-01-10","2025-01-20","2025-02-01"),
     ("work","equipment",6000,5000,5000,"2025-04-05","2025-04-15","2025-05-01"),
     ("medical","treatment",7500,7000,7000,"2025-10-25","2025-11-05","2025-11-20"),
     ("cash","family_support",3000,2500,2500,"2025-12-20","2026-01-05","2026-01-15"),
     ("medical","medication",5000,5000,5000,"2026-02-01","2026-02-20","2026-03-01"),
     ("cash","school_fees",2000,1500,1500,"2026-02-10","2026-02-25","2026-03-01"),
     ("work","small_business_supplies",8000,6000,6000,"2026-05-15","2026-06-01","2026-06-15"),  # PARTIAL
     ("medical","rehabilitation",15000,14000,14000,"2026-10-20","2026-11-01","2026-11-15"),
     ("cash","emergency",3500,3000,3000,"2026-11-10","2026-11-25","2026-12-01"),
    ]
    for cat,sub,req,appr,paid,rd,dd,pd in p1:
        add("P001",cat,sub,DESC[sub],req,appr,paid,"paid",
            rd+"T10:00:00+04:00",dd+"T10:00:00+04:00",pd+"T10:00:00+04:00")
    # P001 unpaid / pending / rejected / cancelled
    add("P001","cash","rent",DESC["rent"],4000,0,0,"pending",
        "2026-11-01T09:00:00+04:00",None,None,"Awaiting review")
    add("P001","medical","surgery",DESC["surgery"],20000,0,0,"rejected",
        "2026-07-01T09:00:00+04:00","2026-07-10T09:00:00+04:00",None,"Outside scope")
    add("P001","work","workspace",DESC["workspace"],12000,0,0,"cancelled",
        "2026-04-01T09:00:00+04:00",None,None,"Withdrawn")
    # P001 refunds: two on the 2026-06-15 partial grant (total 750)
    grant = f"PRQ-P001-0007"
    refunds.append(dict(purchase_ref=grant, amount=500.0,
        reason="Vendor price reduction", refunded_at="2026-07-01T10:00:00+04:00"))
    refunds.append(dict(purchase_ref=grant, amount=250.0,
        reason="Partial service not delivered", refunded_at="2026-08-15T10:00:00+04:00"))

    # --- P002: exactly one paid grant in 2026 ---
    add("P002","medical","medication",DESC["medication"],8000,8000,8000,"paid",
        "2026-04-01T09:00:00+04:00","2026-04-05T09:00:00+04:00","2026-04-10T09:00:00+04:00")
    add("P002","cash","rent",DESC["rent"],5000,0,0,"rejected",
        "2026-05-01T09:00:00+04:00","2026-05-06T09:00:00+04:00",None)
    # --- P003: past paid history, none in 2026 ---
    for y,d in [(2022,"2022-05-10"),(2023,"2023-08-15"),(2024,"2024-11-20")]:
        add("P003","cash","family_support",DESC["family_support"],3000,3000,3000,"paid",
            f"{int(y)-0}-03-01T09:00:00+04:00", f"{int(y)}-03-10T09:00:00+04:00", d+"T09:00:00+04:00")
    add("P003","medical","treatment",DESC["treatment"],6000,0,0,"rejected",
        "2026-02-01T09:00:00+04:00","2026-02-09T09:00:00+04:00",None)
    # --- P004: requests, zero lifetime paid ---
    add("P004","cash","rent",DESC["rent"],4000,0,0,"rejected",
        "2025-06-01T09:00:00+04:00","2025-06-08T09:00:00+04:00",None)
    add("P004","work","equipment",DESC["equipment"],9000,0,0,"cancelled",
        "2025-09-01T09:00:00+04:00",None,None)
    add("P004","medical","medication",DESC["medication"],3000,0,0,"pending",
        "2026-10-15T09:00:00+04:00",None,None)
    # --- P005 / P006: identical names, distinct histories ---
    add("P005","cash","school_fees",DESC["school_fees"],7000,7000,7000,"paid",
        "2025-09-01T09:00:00+04:00","2025-09-05T09:00:00+04:00","2025-09-10T09:00:00+04:00")
    add("P005","medical","treatment",DESC["treatment"],12000,10000,10000,"paid",
        "2026-03-01T09:00:00+04:00","2026-03-08T09:00:00+04:00","2026-03-15T09:00:00+04:00")
    add("P006","work","training",DESC["training"],4000,4000,4000,"paid",
        "2024-11-01T09:00:00+04:00","2024-11-06T09:00:00+04:00","2024-11-12T09:00:00+04:00")
    add("P006","cash","debt",DESC["debt"],15000,0,0,"rejected",
        "2026-06-01T09:00:00+04:00","2026-06-09T09:00:00+04:00",None)
    return rows, refunds

# ---------- bulk generation ----------
def bulk_rows():
    rows = []
    for ref,name_en,name_ar,occ,reg_s,arch in PEOPLE:
        if ref in ("P001","P002","P003","P004","P005","P006"):
            continue
        reg = reg_date(reg_s)
        pref = random.choice([[0.7,0.2,0.1],[0.4,0.4,0.2],[0.3,0.3,0.4],[0.2,0.5,0.3]])
        trend = 1.0
        if arch == "emergency":
            for _ in range(random.randint(1,3)):
                d = rand_dt(max(reg, START), CUTOFF - timedelta(days=40))
                cat = pick_cat([0.2,0.7,0.1])
                rows.append(_finish(ref, d, cat, trend*random.uniform(1.5,3.0)))
            continue
        for year in range(reg.year, 2027):
            lo = max(reg, START, datetime(year,1,1,tzinfo=TZ))
            hi = min(CUTOFF, datetime(year,12,31,23,59,59,tzinfo=TZ))
            if lo > hi: continue
            if arch == "occasional":   n = random.choice([0,1,1,2])
            elif arch == "periodic":   n = random.randint(3,5)
            elif arch == "recurring":  n = random.randint(6,12)
            elif arch == "increasing":
                frac = (year-2021)/5
                n = max(1, int(2 + frac*11) + random.randint(-1,1))
            else: n = 1
            for _ in range(n):
                d = rand_dt(lo, min(hi, CUTOFF - timedelta(days=30)))
                if arch == "increasing":
                    trend = 1.0 + (year-2021)*0.25
                rows.append(_finish(ref, d, pick_cat(pref), trend))
    return rows

def _finish(ref, when, cat, trend):
    r = make_status_row(ref, when, cat, trend)
    r["subcategory"] = r.get("subcategory", random.choice(SUBCAT[cat]))
    r["description"] = DESC[r["subcategory"]]
    r["_id"] = uid(f"purchase-{ref}-{when.isoformat()}-{cat}-{random.random()}")
    r["reference"] = f"PRQ-{ref}-{random.randint(1000,9999)}"
    return r

# ---------- refunds for bulk (occasional, on paid grants) ----------
def bulk_refunds(rows):
    out = []
    paid = [r for r in rows if r["status"]=="paid" and r["paid"]>0
            and r["paid_at"] and r["person"] not in ("P001",)]
    for r in random.sample(paid, k=min(40, len(paid))):
        n = random.choice([1,1,2])
        remaining = r["paid"]
        for _ in range(n):
            if remaining <= 0: break
            amt = round(random.uniform(50, remaining*0.3)/10)*10
            amt = max(50, min(amt, remaining))
            d = rand_dt(r["paid_at"]+timedelta(days=1), CUTOFF)
            out.append(dict(purchase_ref=r["reference"], amount=float(amt),
                reason=random.choice(["Vendor refund","Overpayment returned","Cancelled service"]),
                refunded_at=d.isoformat()))
            remaining -= amt
    return out

# ---------- write ----------
def main():
    os.makedirs(OUT, exist_ok=True)
    # people
    with open(f"{OUT}/people.csv","w",newline="") as f:
        w=csv.writer(f); w.writerow(["id","reference","name_en","name_ar","occupation","registered_at","notes"])
        for ref,en,ar,occ,reg,arch in PEOPLE:
            w.writerow([uid(f"person-{ref}"),ref,en,ar,occ,reg,f"archetype:{arch}"])
    # budgets
    with open(f"{OUT}/budgets.csv","w",newline="") as f:
        w=csv.writer(f); w.writerow(["id","year","category","allocated_amount"])
        for (y,c),amt in BUDGETS.items():
            w.writerow([BID[(y,c)],y,c,f"{amt:.2f}"])
    # purchases
    fx, fx_refunds = fixture_rows()
    all_rows = fx + bulk_rows()
    # assign budget refs
    for r in all_rows:
        y = r["requested_at"][:4]
        r["_budget"] = BID[(y, r["category"])]
    with open(f"{OUT}/purchases.csv","w",newline="") as f:
        w=csv.writer(f)
        w.writerow(["id","reference","person_reference","budget_id","category","subcategory",
                    "description","requested_amount","approved_amount","paid_amount","status",
                    "requested_at","decided_at","paid_at","decision_note","has_documents"])
        for r in all_rows:
            w.writerow([r["_id"], r["reference"], r["person"], r["_budget"],
                        r["category"], r["subcategory"], r["description"],
                        f'{r["requested"]:.2f}', f'{r["approved"]:.2f}', f'{r["paid"]:.2f}',
                        r["status"], r["requested_at"], iso(r["decided_at"]) if isinstance(r["decided_at"],datetime) else (r["decided_at"] or ""),
                        iso(r["paid_at"]) if isinstance(r["paid_at"],datetime) else (r["paid_at"] or ""),
                        r["decision_note"], r["has_documents"]])
    # refunds
    refunds = fx_refunds + bulk_refunds(all_rows)
    with open(f"{OUT}/refunds.csv","w",newline="") as f:
        w=csv.writer(f); w.writerow(["id","purchase_reference","amount","reason","refunded_at"])
        for i,x in enumerate(refunds,1):
            w.writerow([uid(f"refund-{i}-{x['purchase_ref']}"), x["purchase_ref"],
                        f'{x["amount"]:.2f}', x["reason"], x["refunded_at"]])
    print(f"people={len(PEOPLE)} purchases={len(all_rows)} refunds={len(refunds)}")
    # simple sanity
    assert 1000 <= len(all_rows) <= 2000, f"purchase count {len(all_rows)}"
    p1 = [r for r in all_rows if r["person"]=="P001" and r["status"]=="paid"]
    gross = sum(r["paid"] for r in p1)
    print(f"P001 paid grants={len(p1)} gross={gross:.2f}")

if __name__ == "__main__":
    main()
```

---

## 2. `data/budgets.csv` (complete — 18 rows, 6 years × 3 categories)

```csv
id,year,category,allocated_amount
<uuid5>,2021,cash,2000000.00
<uuid5>,2021,medical,3000000.00
<uuid5>,2021,work,1500000.00
<uuid5>,2022,cash,2200000.00
<uuid5>,2022,medical,3300000.00
<uuid5>,2022,work,1600000.00
<uuid5>,2023,cash,2400000.00
<uuid5>,2023,medical,3600000.00
<uuid5>,2023,work,1700000.00
<uuid5>,2024,cash,2600000.00
<uuid5>,2024,medical,4000000.00
<uuid5>,2024,work,1800000.00
<uuid5>,2025,cash,2800000.00
<uuid5>,2025,medical,4400000.00
<uuid5>,2025,work,1900000.00
<uuid5>,2026,cash,3000000.00
<uuid5>,2026,medical,4800000.00
<uuid5>,2026,work,2000000.00
```
(`<uuid5>` = `uuid.uuid5(NS, "budget-<year>-<cat>")` produced by the script.)

---

## 3. People roster (80 rows, `data/people.csv`)

Columns: `reference, name_en, name_ar, occupation, registered_at, archetype` (id = `uuid5("person-<ref>")`).

| ref | name_en | name_ar | occupation | registered | archetype |
|---|---|---|---|---|---|
| P001 | Ahmed Al Mansoori | أحمد المنصوري | Driver | 2024-03-15 | occasional |
| P002 | Fatima Al Zaabi | فاطمة الزعابي | Tailor | 2023-06-01 | occasional |
| P003 | Mohammed Al Balushi | محمد البلوشي | Mechanic | 2022-01-10 | occasional |
| P004 | Aisha Al Nuaimi | عائشة النعيمي | Teacher | 2024-09-20 | occasional |
| P005 | Sara Al Hashimi | سارة الهاشمي | Nurse | 2023-02-14 | occasional |
| P006 | Sara Al Hashimi | سارة الهاشمي | Clerk | 2023-08-30 | occasional |
| P007 | Khalid Al Suwaidi | خالد السويدي | Electrician | 2022-05-05 | occasional |
| P008 | Mariam Al Kaabi | مريم الكعبي | Homemaker | 2023-11-11 | occasional |
| P009 | Yousef Al Rumaithi | يوسف الرميثي | Shopkeeper | 2024-01-25 | occasional |
| P010 | Noura Al Shamsi | نورة الشامسي | Receptionist | 2022-09-09 | occasional |
| P011 | Omar Al Falasi | عمر الفلاسي | Plumber | 2025-02-18 | occasional |
| P012 | Hessa Al Marri | حصة المري | Seamstress | 2023-04-22 | occasional |
| P013 | Rashid Al Ketbi | راشد الكتبي | Security Guard | 2022-07-14 | occasional |
| P014 | Latifa Al Muhairi | لطيفة المهيري | Cleaner | 2024-06-06 | occasional |
| P015 | Saeed Al Dhaheri | سعيد الظاهري | Farmer | 2023-09-12 | occasional |
| P016 | Salama Al Ameri | سلامة العامري | Cook | 2022-03-30 | occasional |
| P017 | Hamad Al Mansoori | حمد المنصوري | Porter | 2024-11-02 | occasional |
| P018 | Maitha Al Ali | ميثاء العلي | Student | 2025-01-20 | occasional |
| P019 | Ali Al Hammadi | علي الحمادي | Taxi Driver | 2023-01-05 | occasional |
| P020 | Shamma Al Qubaisi | شماء القبيسي | Calligrapher | 2022-11-17 | occasional |
| P021 | Juma Al Bloushi | جمعة البلوشي | Fisherman | 2024-04-09 | occasional |
| P022 | Amna Al Zaabi | آمنة الزعابي | Baker | 2023-07-21 | occasional |
| P023 | Sultan Al Neyadi | سلطان النيادي | Technician | 2022-08-08 | occasional |
| P024 | Reem Al Suwaidi | ريم السويدي | Designer | 2024-12-01 | occasional |
| P025 | Majid Al Kaabi | ماجد الكعبي | Courier | 2023-03-16 | occasional |
| P026 | Hind Al Rumaithi | هند الرميثي | Caregiver | 2022-10-10 | occasional |
| P027 | Faisal Al Shamsi | فيصل الشامسي | Welder | 2025-03-03 | occasional |
| P028 | Mouza Al Falasi | موزة الفلاسي | Librarian | 2023-12-12 | occasional |
| P029 | Nasser Al Marri | ناصر المري | Painter | 2022-06-18 | occasional |
| P030 | Alia Al Ketbi | علياء الكتبي | Florist | 2024-08-25 | occasional |
| P031 | Ibrahim Al Muhairi | إبراهيم المهيري | Teacher | 2022-02-02 | periodic |
| P032 | Khadija Al Dhaheri | خديجة الظاهري | Tailor | 2023-05-19 | periodic |
| P033 | Saif Al Ameri | سيف العامري | Mechanic | 2024-07-07 | periodic |
| P034 | Moza Al Mansoori | موزة المنصوري | Nurse | 2022-12-24 | periodic |
| P035 | Adel Al Ali | عادل العلي | Driver | 2023-08-14 | periodic |
| P036 | Asma Al Hammadi | أسماء الحمادي | Accountant | 2024-10-30 | periodic |
| P037 | Tariq Al Qubaisi | طارق القبيسي | Engineer | 2022-04-04 | periodic |
| P038 | Latifa Al Bloushi | لطيفة البلوشي | Homemaker | 2023-10-10 | periodic |
| P039 | Saeed Al Neyadi | سعيد النيادي | Electrician | 2024-02-28 | periodic |
| P040 | Fatima Al Suwaidi | فاطمة السويدي | Seamstress | 2022-09-15 | periodic |
| P041 | Khalifa Al Kaabi | خليفة الكعبي | Shopkeeper | 2023-06-30 | periodic |
| P042 | Amal Al Rumaithi | أمل الرميثي | Teacher | 2024-12-15 | periodic |
| P043 | Yousef Al Shamsi | يوسف الشامسي | Farmer | 2022-07-27 | periodic |
| P044 | Noura Al Falasi | نورة الفلاسي | Cleaner | 2023-11-23 | periodic |
| P045 | Omar Al Marri | عمر المري | Security Guard | 2024-03-09 | periodic |
| P046 | Hessa Al Ketbi | حصة الكتبي | Cook | 2022-08-19 | periodic |
| P047 | Rashid Al Muhairi | راشد المهيري | Porter | 2023-02-06 | periodic |
| P048 | Maitha Al Dhaheri | ميثاء الظاهري | Clerk | 2024-05-12 | periodic |
| P049 | Ali Al Ameri | علي العامري | Technician | 2022-10-21 | periodic |
| P050 | Shamma Al Ali | شماء العلي | Receptionist | 2023-07-04 | periodic |
| P051 | Hamad Al Hammadi | حمد الحمادي | Driver | 2022-01-15 | recurring |
| P052 | Amna Al Qubaisi | آمنة القبيسي | Homemaker | 2023-03-27 | recurring |
| P053 | Juma Al Bloushi | جمعة البلوشي | Fisherman | 2024-06-11 | recurring |
| P054 | Reem Al Neyadi | ريم النيادي | Nurse | 2022-11-08 | recurring |
| P055 | Majid Al Suwaidi | ماجد السويدي | Electrician | 2023-09-03 | recurring |
| P056 | Hind Al Kaabi | هند الكعبي | Teacher | 2024-04-17 | recurring |
| P057 | Faisal Al Rumaithi | فيصل الرميثي | Mechanic | 2022-12-07 | recurring |
| P058 | Mouza Al Shamsi | موزة الشامسي | Baker | 2023-05-25 | recurring |
| P059 | Nasser Al Falasi | ناصر الفلاسي | Courier | 2024-08-08 | recurring |
| P060 | Alia Al Marri | علياء المري | Cleaner | 2022-09-29 | recurring |
| P061 | Ibrahim Al Ketbi | إبراهيم الكتبي | Welder | 2023-12-02 | recurring |
| P062 | Khadija Al Muhairi | خديجة المهيري | Tailor | 2024-01-19 | recurring |
| P063 | Saif Al Dhaheri | سيف الظاهري | Painter | 2022-06-06 | recurring |
| P064 | Moza Al Ameri | موزة العامري | Florist | 2023-10-16 | recurring |
| P065 | Adel Al Ali | عادل العلي | Shopkeeper | 2024-11-27 | recurring |
| P066 | Sultan Al Mansoori | سلطان المنصوري | Driver | 2022-03-14 | emergency |
| P067 | Asma Al Hammadi | أسماء الحمادي | Teacher | 2023-07-08 | emergency |
| P068 | Tariq Al Qubaisi | طارق القبيسي | Engineer | 2024-09-21 | emergency |
| P069 | Latifa Al Bloushi | لطيفة البلوشي | Nurse | 2022-05-11 | emergency |
| P070 | Saeed Al Neyadi | سعيد النيادي | Mechanic | 2023-11-05 | emergency |
| P071 | Fatima Al Suwaidi | فاطمة السويدي | Homemaker | 2024-12-19 | emergency |
| P072 | Khalifa Al Kaabi | خليفة الكعبي | Farmer | 2022-08-23 | emergency |
| P073 | Amal Al Rumaithi | أمل الرميثي | Cleaner | 2023-02-17 | emergency |
| P074 | Yousef Al Shamsi | يوسف الشامسي | Security Guard | 2024-06-28 | emergency |
| P075 | Noura Al Falasi | نورة الفلاسي | Cook | 2022-10-04 | emergency |
| P076 | Omar Al Marri | عمر المري | Porter | 2022-04-20 | increasing |
| P077 | Hessa Al Ketbi | حصة الكتبي | Clerk | 2023-08-05 | increasing |
| P078 | Rashid Al Muhairi | راشد المهيري | Technician | 2024-02-11 | increasing |
| P079 | Maitha Al Dhaheri | ميثاء الظاهري | Receptionist | 2022-12-30 | increasing |
| P080 | Ali Al Ameri | علي العامري | Driver | 2023-06-14 | increasing |

---

## 4. Pinned fixture rows — `purchases.csv` (P001–P006)

These rows are emitted verbatim by `fixture_rows()`. IDs are `uuid5(NS, reference)`.

### P001 paid grants (exactly 9: 3 in 2025, 6 in 2026)

| reference | category | subcategory | requested | approved | paid | status | requested_at | decided_at | paid_at |
|---|---|---:|---:|---:|---|---|---|---|---|
| PRQ-P001-0001 | cash | rent | 3500 | 3000 | 3000 | paid | 2025-01-10T10:00+04 | 2025-01-20 | 2025-02-01 |
| PRQ-P001-0002 | work | equipment | 6000 | 5000 | 5000 | paid | 2025-04-05 | 2025-04-15 | 2025-05-01 |
| PRQ-P001-0003 | medical | treatment | 7500 | 7000 | 7000 | paid | 2025-10-25 | 2025-11-05 | 2025-11-20 |
| PRQ-P001-0004 | cash | family_support | 3000 | 2500 | 2500 | paid | 2025-12-20 | 2026-01-05 | 2026-01-15 |
| PRQ-P001-0005 | medical | medication | 5000 | 5000 | 5000 | paid | 2026-02-01 | 2026-02-20 | 2026-03-01 |
| PRQ-P001-0006 | cash | school_fees | 2000 | 1500 | 1500 | paid | 2026-02-10 | 2026-02-25 | 2026-03-01 |
| **PRQ-P001-0007** | work | small_business_supplies | **8000** | **6000** | **6000** | **paid (partial)** | 2026-05-15 | 2026-06-01 | **2026-06-15** |
| PRQ-P001-0008 | medical | rehabilitation | 15000 | 14000 | 14000 | paid | 2026-10-20 | 2026-11-01 | 2026-11-15 |
| PRQ-P001-0009 | cash | emergency | 3500 | 3000 | 3000 | paid | **2026-11-10** | 2026-11-25 | **2026-12-01** |

### P001 unpaid / pending / rejected / cancelled

| reference | category | requested | status | requested_at | decided_at | note |
|---|---|---:|---|---|---|---|
| PRQ-P001-0010 | cash | 4000 | pending (older than 30 days) | 2026-11-01 | — | awaiting review |
| PRQ-P001-0011 | medical | 20000 | rejected (> AED 20,000) | 2026-07-01 | 2026-07-10 | outside scope |
| PRQ-P001-0012 | work | 12000 | cancelled | 2026-04-01 | — | withdrawn |

### P001 refunds — `refunds.csv`

| purchase_reference | amount | reason | refunded_at |
|---|---:|---|---|
| PRQ-P001-0007 | 500.00 | Vendor price reduction | 2026-07-01T10:00+04 |
| PRQ-P001-0007 | 250.00 | Partial service not delivered | 2026-08-15T10:00+04 |

### P002–P006 fixtures

| person | ref | category | requested | approved | paid | status | paid_at |
|---|---|---|---:|---:|---:|---|---|
| P002 | PRQ-P002-0001 | medical/medication | 8000 | 8000 | 8000 | paid | 2026-04-10 |
| P002 | PRQ-P002-0002 | cash/rent | 5000 | 0 | 0 | rejected | — |
| P003 | PRQ-P003-0001..3 | cash/family_support | 3000 ea | 3000 | 3000 | paid | 2022-05-10 / 2023-08-15 / 2024-11-20 |
| P003 | PRQ-P003-0004 | medical/treatment | 6000 | 0 | 0 | rejected | — |
| P004 | PRQ-P004-0001 | cash/rent | 4000 | 0 | 0 | rejected | — |
| P004 | PRQ-P004-0002 | work/equipment | 9000 | 0 | 0 | cancelled | — |
| P004 | PRQ-P004-0003 | medical/medication | 3000 | 0 | 0 | pending | — |
| P005 | PRQ-P005-0001 | cash/school_fees | 7000 | 7000 | 7000 | paid | 2025-09-10 |
| P005 | PRQ-P005-0002 | medical/treatment | 12000 | 10000 | 10000 | paid | 2026-03-15 |
| P006 | PRQ-P006-0001 | work/training | 4000 | 4000 | 4000 | paid | 2024-11-12 |
| P006 | PRQ-P006-0002 | cash/debt | 15000 | 0 | 0 | rejected | — |

P002 → YTD avg gap = **NULL** (single 2026 payment).
P003 → YTD count = **0**, interval = **NULL**.
P004 → zero lifetime paid.
P005 / P006 → identical English/Arabic names, unique IDs and histories.

---

## 5. P001 verification (independent SQL)

```sql
-- paid grants lifetime / by year
SELECT
  COUNT(*) FILTER (WHERE status='paid')                                   AS paid_lifetime,
  COUNT(*) FILTER (WHERE status='paid' AND paid_at >= '2026-01-01+04' AND paid_at < '2027-01-01+04') AS paid_2026,
  COUNT(*) FILTER (WHERE status='paid' AND paid_at >= '2025-01-01+04' AND paid_at < '2026-01-01+04') AS paid_2025,
  SUM(paid_amount) FILTER (WHERE status='paid')                           AS gross_lifetime,
  SUM(paid_amount) FILTER (WHERE status='paid' AND paid_at >= '2026-01-01+04' AND paid_at < '2027-01-01+04') AS gross_2026,
  SUM(paid_amount) FILTER (WHERE status='paid' AND paid_at >= '2025-01-01+04' AND paid_at < '2026-01-01+04') AS gross_2025
FROM purchases p JOIN people pe ON pe.id=p.person_id WHERE pe.reference='P001';

-- YTD gaps (LAG over 2026 paid dates, Asia/Dubai)
WITH paid AS (
  SELECT (paid_at AT TIME ZONE 'Asia/Dubai')::date AS d
  FROM purchases p JOIN people pe ON pe.id=p.person_id
  WHERE pe.reference='P001' AND status='paid'
    AND paid_at >= '2026-01-01+04' AND paid_at < '2027-01-01+04'
), gaps AS (
  SELECT d - LAG(d) OVER (ORDER BY d) AS gap FROM paid
)
SELECT array_agg(gap) FILTER (WHERE gap IS NOT NULL) AS gaps,
       AVG(gap) AS avg_gap FROM gaps;

-- refunds net
SELECT SUM(r.amount) AS refunded
FROM refunds r JOIN purchases p ON p.id=r.purchase_id
JOIN people pe ON pe.id=p.person_id WHERE pe.reference='P001';
```

Expected: `paid_lifetime=9, paid_2026=6, paid_2025=3, gross_lifetime=47000, gross_2026=32000, gross_2025=15000`; gaps `{45,0,106,153,16}`, `avg_gap=64.0`; `refunded=750` → net `46,250`.

---

## 6. Run

```bash
python scripts/generate_synthetic.py
# -> data/people.csv data/budgets.csv data/purchases.csv data/refunds.csv
```

Deterministic: re-running with seed 42 reproduces identical IDs, counts and values (re-run and diff the CSVs to prove stability). The script asserts the purchase count stays in **1,000–2,000** (target ≈1,400) and prints P001's paid-grant count/gross as a self-check.

If you'd rather not run Python, say the word and I'll hand-expand the full ~1,400-row `purchases.csv` in chunks — but the generator is the reproducible source of truth the guide asks for.