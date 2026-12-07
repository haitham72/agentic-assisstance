import csv
from datetime import datetime

import pytest

import generate_data

AS_OF = datetime(2026, 12, 7, 23, 59, 59)
FILES = ["people.csv", "budgets.csv", "purchases.csv", "refunds.csv"]


def rd(d, name):
    with open(d / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def t(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S") if s else None


@pytest.fixture(scope="module")
def purchases(built):
    return rd(built, "purchases.csv")


def paid_of(rows, ref):
    return [r for r in rows if r["person_reference"] == ref and int(r["paid_amount"]) > 0]


def test_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate_data.generate(a)
    generate_data.generate(b)
    for f in FILES:
        assert (a / f).read_bytes() == (b / f).read_bytes(), f


def test_purchase_count(purchases):
    assert 1000 <= len(purchases) <= 2000


def test_p001(built, purchases):
    paid = paid_of(purchases, "P001")
    assert len(paid) == 9
    gross = sum(int(r["paid_amount"]) for r in paid)
    assert gross == 47000
    refs = {r["reference"] for r in purchases if r["person_reference"] == "P001"}
    refunded = sum(int(r["amount"]) for r in rd(built, "refunds.csv") if r["purchase_reference"] in refs)
    assert refunded == 750 and gross - refunded == 46250
    days = sorted(t(r["paid_at"]) for r in paid if r["paid_at"].startswith("2026"))
    gaps = [(b.date() - a.date()).days for a, b in zip(days, days[1:])]
    assert gaps == [45, 0, 106, 153, 16]
    assert sum(gaps) / len(gaps) == 64.0


def test_p002_to_p006(purchases):
    assert len([r for r in paid_of(purchases, "P002") if r["paid_at"].startswith("2026")]) == 1
    p3 = paid_of(purchases, "P003")
    assert p3 and not [r for r in p3 if r["paid_at"].startswith("2026")]
    assert paid_of(purchases, "P004") == []
    assert any(r["person_reference"] == "P004" for r in purchases)


def test_p005_p006_same_name_different_reference(built):
    people = {r["reference"]: r for r in rd(built, "people.csv")}
    assert people["P005"]["name_en"] == people["P006"]["name_en"]
    assert people["P005"]["name_ar"] == people["P006"]["name_ar"]
    assert people["P005"]["id"] != people["P006"]["id"]


def test_p001_rejected_surgery_requests_over_20000(purchases):
    (row,) = [r for r in purchases if r["person_reference"] == "P001" and r["status"] == "rejected"]
    assert row["subcategory"] == "surgery" and int(row["requested_amount"]) > 20000


def test_row_invariants(built, purchases):
    refs = [r["reference"] for r in purchases]
    assert len(set(refs)) == len(refs)
    assert len({r["id"] for r in purchases}) == len(purchases)
    for r in purchases:
        req, appr, paid = (int(r[k]) for k in ("requested_amount", "approved_amount", "paid_amount"))
        assert 0 <= paid <= appr <= req, r["reference"]
        assert r["status"] in ("pending", "on_hold", "approved", "paid", "rejected", "cancelled")
        assert r["category"] in ("cash", "medical", "office")
        if r["status"] in ("pending", "on_hold", "rejected", "cancelled"):
            assert paid == 0, r["reference"]
        if r["status"] in ("pending", "on_hold"):
            assert not r["decided_at"], r["reference"]
        if paid > 0:
            assert r["paid_at"] and r["status"] == "paid", r["reference"]
        if r["status"] in ("approved", "paid"):
            assert r["decided_at"] and appr > 0, r["reference"]
        if r["paid_at"]:
            assert paid > 0 and r["decided_at"], r["reference"]
        seq = [t(r["requested_at"]), t(r["decided_at"]), t(r["paid_at"])]
        seq = [x for x in seq if x]
        assert seq == sorted(seq) and seq[-1] <= AS_OF, r["reference"]

    by_ref = {r["reference"]: r for r in purchases}
    refunds = rd(built, "refunds.csv")
    assert len({r["id"] for r in refunds}) == len(refunds)
    totals = {}
    for f in refunds:
        p = by_ref[f["purchase_reference"]]
        assert p["paid_at"] and t(f["refunded_at"]) > t(p["paid_at"]), f["id"]
        assert t(f["refunded_at"]) <= AS_OF
        totals[p["reference"]] = totals.get(p["reference"], 0) + int(f["amount"])
    for ref, tot in totals.items():
        assert tot <= int(by_ref[ref]["paid_amount"]), ref
    fixtures = set(generate_data.FIXTURES) - {"P001"}
    assert not [f for f in refunds if by_ref[f["purchase_reference"]]["person_reference"] in fixtures]


def test_someone_has_three_requests_in_last_30_days(purchases):
    counts = {}
    for r in purchases:
        if t(r["requested_at"]) >= datetime(2026, 11, 8):   # last 30 calendar days incl. as_of day
            counts[r["person_reference"]] = counts.get(r["person_reference"], 0) + 1
    assert max(counts.values()) >= 3


def test_shared_first_name_saeed(built):
    saeed = [r for r in rd(built, "people.csv") if r["name_en"].split()[0] == "Saeed"]
    assert len(saeed) >= 3


def test_no_event_clamped_to_cutoff(purchases):
    cutoff = "2026-12-07 23:59:59"
    for r in purchases:
        assert r["decided_at"] != cutoff and r["paid_at"] != cutoff, r["reference"]


def test_screen_fields(built, purchases):
    import re
    refs = [r["reference"] for r in purchases]
    for r in purchases:
        assert re.fullmatch(r"AssistanceReq/\d{4}/\d{2}/\d{4}", r["reference"]), r["reference"]
        assert r["reference"][14:21] == r["requested_at"][:7].replace("-", "/"), r["reference"]
        assert r["created_by"]
        assert bool(r["decided_by"]) == bool(r["decided_at"]), r["reference"]
        assert bool(r["payment_voucher"]) == (int(r["paid_amount"]) > 0), r["reference"]
        if r["payment_voucher"]:
            assert re.fullmatch(r"PV/\d{6}/\d{3}", r["payment_voucher"])
            assert r["payment_voucher"][3:9] == r["paid_at"][:7].replace("-", "")
    assert refs == sorted(refs, key=lambda x: x.split("/")[-1])
    assert len({r["payment_voucher"] for r in purchases if r["payment_voucher"]}) == sum(1 for r in purchases if r["payment_voucher"])
    assert any(r["status"] == "on_hold" for r in purchases)
    assert not any(r["status"] == "partially_approved" for r in purchases)
    ppl = rd(built, "people.csv")
    eids = [p["emirates_id"] for p in ppl]
    assert len(set(eids)) == len(eids)
    for p in ppl:
        assert re.fullmatch(r"784-(19[6-9]\d|200[0-3])-\d{7}-\d", p["emirates_id"]), p["emirates_id"]
        assert p["gender"] in ("male", "female") and p["nationality"] and p["photo_url"] == ""
    assert len({p["nationality"] for p in ppl}) >= 4
    assert {p["gender"] for p in ppl} == {"male", "female"}
