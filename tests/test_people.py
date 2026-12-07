import pytest

from app import people
from app.db import ro_engine


@pytest.fixture(scope="module")
def eng(built):
    e = ro_engine(built / "assistance.db")
    yield e
    e.dispose()


def refs(rows):
    return [r["person_reference"] for r in rows]


def test_saeed_matches_three(eng):
    assert refs(people.find_by_name("Saeed", eng)) == ["P015", "P039", "P070"]
    assert refs(people.find_by_name("SAEED", eng)) == ["P015", "P039", "P070"]


def test_same_name_gives_p005_and_p006(eng):
    assert refs(people.find_by_name("Sara Al Hashimi", eng)) == ["P005", "P006"]


def test_full_name_unique(eng):
    assert refs(people.find_by_name("Ahmed Al Mansoori", eng)) == ["P001"]


def test_zero_matches_and_whole_word(eng):
    assert people.find_by_name("Waseem", eng) == []
    assert people.find_by_name("Sae", eng) == []
    assert people.find_by_name("   ", eng) == []
    assert people.find_by_name("100%", eng) == []


def test_arabic_and_partial_name(eng):
    assert refs(people.find_by_name("أحمد المنصوري", eng)) == ["P001"]
    assert "P001" in refs(people.find_by_name("mansoori", eng))


def test_candidate_fields_and_reference(eng):
    (p,) = people.find_by_reference("p001", eng)
    assert {"person_reference", "name_en", "name_ar", "occupation", "registered_at", "total_paid_aed"} <= p.keys()
    assert p["total_paid_aed"] == 47000


def test_emirates_id_lookup_and_mask(eng):
    from app.schema import PersonEid
    rows = people.find_by_emirates_id(_eid(eng, "P001"), eng)
    assert [r["person_reference"] for r in rows] == ["P001"]
    assert "emirates_id" not in rows[0]               # candidates never carry the ID
    assert people.mask_eid("784-1986-1625047-4") == "784-****-*****-4"
    assert people.find_people(PersonEid(emirates_id=_eid(eng, "P001")), eng)[0]["person_reference"] == "P001"
    assert people.find_by_emirates_id("784-1900-0000000-0", eng) == []


def _eid(eng, ref):
    from sqlalchemy import text
    with eng.connect() as c:
        return c.execute(text("select emirates_id from people where reference=:r"), {"r": ref}).scalar()
