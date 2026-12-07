"""Value-matching comparator: ignores column names, extra actual columns are fine."""


def _norm(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    return v


def _in_order(expected_vals, actual_vals):  # kept for callers that need ordered matching
    """True if expected_vals appear in actual_vals as an in-order subsequence."""
    it = iter(_norm(a) for a in actual_vals)
    return all(any(e == a for a in it) for e in (_norm(x) for x in expected_vals))


def _all_present(expected_vals, actual_vals):
    pool = [_norm(a) for a in actual_vals]
    for e in (_norm(x) for x in expected_vals):
        if e not in pool:
            return False
        pool.remove(e)
    return True


def compare(expected: dict, actual):
    """Return (ok, reason).

    value:   actual = rows; exactly one row, every expected value appears in it.
    contains_row: every expected row appears (as a multiset of values) in some actual row.
    rows:    actual = rows; same row count, each expected row's values appear in the actual row at
             the same position (as a multiset: column order inside a row does not matter).
    clarify: actual = list of person references; same set as expected candidates.
    """
    kind = expected["kind"]
    if kind == "clarify":
        got, want = sorted(actual or []), sorted(expected["candidates"])
        return (got == want, "" if got == want else f"candidates {got} != {want}")
    rows = actual
    if kind == "value":
        if len(rows) != 1:
            return False, f"expected 1 row, got {len(rows)}"
        ok = _all_present(expected["values"], rows[0])
        return ok, "" if ok else f"values {expected['values']} not in row {rows[0]}"
    if kind == "contains_row":
        for e in expected["rows"]:
            if not any(_all_present(e, a) for a in rows):
                return False, f"no actual row contains {e}"
        return True, ""
    if kind == "rows":
        if len(rows) != len(expected["rows"]):
            return False, f"expected {len(expected['rows'])} rows, got {len(rows)}"
        for i, (e, a) in enumerate(zip(expected["rows"], rows)):
            if not _all_present(e, a):
                return False, f"row {i}: {e} not in {a}"
        return True, ""
    return False, f"unknown kind {kind!r}"
