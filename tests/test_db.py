import sqlite3

import pytest
from sqlalchemy import text

from app.db import ro_connect, ro_engine
from test_data import rd


@pytest.fixture(scope="module")
def eng(built):
    e = ro_engine(built / "assistance.db")
    yield e
    e.dispose()


def q(eng, sql, **kw):
    with eng.connect() as c:
        return c.execute(text(sql), kw).all()


def test_row_counts_match_csvs(built, eng):
    for table, name in [("people", "people"), ("budgets", "budgets"),
                        ("purchases", "purchases"), ("refunds", "refunds")]:
        assert q(eng, f"SELECT COUNT(*) FROM {table}")[0][0] == len(rd(built, f"{name}.csv"))


def test_view_grain(built, eng):
    assert q(eng, "SELECT COUNT(*), COUNT(DISTINCT assistance_id) FROM v_exec_assistance")[0] \
        == (len(rd(built, "purchases.csv")),) * 2
    assert q(eng, "SELECT COUNT(*), COUNT(DISTINCT person_id) FROM v_exec_people")[0] \
        == (len(rd(built, "people.csv")),) * 2


def test_p001_through_views(eng):
    r = q(eng, """SELECT SUM(is_paid), SUM(paid_amount), SUM(refunded_amount), SUM(net_paid_amount)
                  FROM v_exec_assistance WHERE person_reference='P001'""")[0]
    assert tuple(r) == (9, 47000, 750, 46250)
    p = q(eng, """SELECT total_paid_grants, total_paid_aed, total_refunded_aed, net_assistance_aed
                  FROM v_exec_people WHERE person_reference='P001'""")[0]
    assert tuple(p) == (9, 47000, 750, 46250)


def test_p001_gaps_2026(eng):
    rows = q(eng, """
        SELECT gap FROM (
          SELECT julianday(paid_date) - julianday(LAG(paid_date) OVER (ORDER BY paid_date, reference)) AS gap
          FROM v_exec_assistance WHERE person_reference='P001' AND is_paid=1 AND paid_year=2026)
        WHERE gap IS NOT NULL""")
    gaps = [int(r[0]) for r in rows]
    assert gaps == [45, 0, 106, 153, 16]
    assert sum(gaps) / len(gaps) == 64.0


def test_p004_zero_paid_still_listed(eng):
    r = q(eng, """SELECT total_paid_grants, total_requests, first_grant_date, average_grant_amount
                  FROM v_exec_people WHERE person_reference='P004'""")
    assert tuple(r[0]) == (0, 3, None, None)


def test_p005_p006_separate(eng):
    r = q(eng, "SELECT person_reference, total_paid_aed FROM v_exec_people "
               "WHERE person_reference IN ('P005','P006') ORDER BY 1")
    assert [tuple(x) for x in r] == [("P005", 17000), ("P006", 4000)]


def test_people_total_matches_base(eng):
    a = q(eng, "SELECT SUM(total_paid_aed) FROM v_exec_people")[0][0]
    b = q(eng, "SELECT SUM(paid_amount) FROM purchases")[0][0]
    assert a == b


def test_last_30_days_view(eng):
    assert q(eng, "SELECT MAX(requests_last_30_days) FROM v_exec_people")[0][0] >= 3


def test_read_only_connection_rejects_writes(built):
    conn = ro_connect(built / "assistance.db")
    with pytest.raises(sqlite3.Error):
        conn.execute("INSERT INTO app_config (id, as_of) VALUES (2, 'x')")
    conn.close()
