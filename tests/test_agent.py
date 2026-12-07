import json
import re

import pytest

from app import agent, llm
from conftest import canned

THIS_YEAR = {"mode": "preset", "preset": "this_year"}


def J(**kw):
    kw.setdefault("period", {"mode": "preset", "preset": "all_time"})
    kw.setdefault("metrics", [])
    kw.setdefault("person", None)
    return json.dumps(kw)


@pytest.fixture(autouse=True)
def _fresh(db):
    agent.SESSIONS.clear()


def test_answer_with_person_name():
    f = canned(J(person={"name": "Ahmed Al Mansoori"}, metrics=["paid_count"], period=THIS_YEAR))
    r = agent.ask("s", "How many grants did Ahmed get this year?", False, "fake-model", complete=f)
    assert r.status == "answer" and r.error is None
    assert r.steps["rows"] == [[6]] and r.steps["columns"] == ["paid_count"]
    assert r.steps["person"] == {"person_reference": "P001", "name_en": "Ahmed Al Mansoori"}
    assert r.steps["resolved_period"] == {"label": "this year", "start": "2026-01-01", "end_exclusive": "2026-12-08"}
    assert "6" in r.answer and "P001" in r.answer and "2026-01-01" in r.answer
    assert r.sql_calls == 2 and r.repairs == 0 and r.model == "fake-model"
    assert set(r.timing_ms) == {"llm", "db", "total"}
    assert "person_id" not in json.dumps(r.candidates)
    assert "?" in r.steps["sql"] and "P001" not in r.steps["sql"]


def test_reference_skips_nothing_but_counts_lookup():
    f = canned(J(person={"reference": "P001"}, metrics=["paid_count", "paid_aed"]))
    r = agent.ask("s", "q", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["rows"] == [[9, 47000]]
    assert "AED 47,000" in r.answer and r.sql_calls == 2


def test_no_person_one_sql_call_and_ranking():
    f = canned(J(metrics=["paid_aed"], group_by="person", include_top_ties=True, period=THIS_YEAR))
    r = agent.ask("s", "who is top", False, "fake-model", complete=f)
    assert r.status == "answer" and r.sql_calls == 1
    assert r.steps["columns"] == ["person_reference", "name_en", "paid_aed"]
    assert r.steps["rows"][0][0] in r.answer


def test_clarify_then_choose_then_follow_up():
    f = canned(J(person={"name": "Saeed"}, metrics=["paid_count"], period=THIS_YEAR),
               J(person={"reference": "P015"}, metrics=["paid_count"], period={"mode": "preset", "preset": "last_year"}))
    r = agent.ask("s", "How many grants did Saeed get this year?", False, "fake-model", complete=f)
    assert r.status == "clarify" and r.sql_calls == 1
    assert [c["person_reference"] for c in r.candidates] == ["P015", "P039", "P070"]
    assert set(r.candidates[0]) == {"person_reference", "name_en", "name_ar", "occupation", "registered_at", "total_paid_aed"}
    assert r.steps["query_spec"]["person"] == {"name": "Saeed"} and r.steps["rows"] is None
    c = agent.choose("s", "P015")
    assert c.status == "answer" and c.steps["person"]["person_reference"] == "P015" and c.sql_calls == 2
    assert "Saeed Al Dhaheri" in c.answer
    # follow-up carries the context person and previous query
    r2 = agent.ask("s", "and last year?", False, "fake-model", complete=f)
    assert r2.status == "answer"
    user_msg = f.calls[1]["messages"][-1]["content"]
    assert "previous person = P015 (Saeed Al Dhaheri)" in user_msg and "paid_count" in user_msg
    assert agent.choose("s", "P015").status == "error"      # nothing pending any more


def test_choose_without_pending_and_reset():
    assert agent.choose("nope", "P001").error["stage"] == "person"
    f = canned(J(person={"name": "Saeed"}, metrics=["paid_count"]))
    agent.ask("s", "q", False, "fake-model", complete=f)
    agent.reset("s")
    assert agent.choose("s", "P015").status == "error"


def test_not_found():
    f = canned(J(person={"name": "Waseem"}, metrics=["paid_count"]))
    r = agent.ask("s", "How many grants did Waseem get?", False, "fake-model", complete=f)
    assert r.status == "not_found" and "Waseem" in r.answer and r.sql_calls == 1
    f = canned(J(person={"reference": "P999"}, metrics=["paid_count"]))
    assert agent.ask("s", "q", False, "fake-model", complete=f).status == "not_found"


def test_zero_and_null_values_render():
    f = canned(J(person={"reference": "P004"}, metrics=["paid_count"]))
    assert "0 paid grants" in agent.ask("s", "q", False, "fake-model", complete=f).answer
    f = canned(J(person={"reference": "P002"}, metrics=["avg_gap_days"], period=THIS_YEAR))
    r = agent.ask("s", "q", False, "fake-model", complete=f)
    assert r.steps["rows"] == [[None]] and "n/a" in r.answer


def test_render_answer_omits_everyone_and_all_time_and_shows_filters():
    f = canned(J(metrics=["distinct_people"], filters={"gender": "female", "tags": ["divorced"]}))
    r = agent.ask("s", "how many divorced women", False, "fake-model", complete=f)
    assert r.status == "answer"
    assert "Everyone:" not in r.answer and "for all time" not in r.answer
    assert "people" in r.answer and "female" in r.answer and "divorced" in r.answer
    n = r.steps["rows"][0][0]
    assert r.spoken_summary == f"There are {n} divorced women in the records."


@pytest.mark.parametrize(("query", "spec", "expect"), [
    ("How many grants did Ahmed get this year?",
     {"person": {"reference": "P001"}, "metrics": ["paid_count"], "period": THIS_YEAR},
     "Here is the summary for Ahmed Al Mansoori: 6 paid grants this year."),
    ("Show Ahmed's latest requests",
     {"person": {"reference": "P001"}, "mode": "list", "limit": 5},
     "Here are the 5 latest requests for Ahmed Al Mansoori."),
    ("Show how much we paid by category",
     {"metrics": ["paid_aed"], "group_by": "category"},
     "Here is the breakdown across 3 categories, with "),
    ("How often have we paid Ahmed?",
     {"person": {"reference": "P001"}, "mode": "gaps"},
     "Here are the intervals between 9 paid grants for Ahmed Al Mansoori."),
    ("Show Ahmed's requests from 2021",
     {"person": {"reference": "P001"}, "mode": "list", "period": {"mode": "calendar_year", "year": 2021}},
     "There are no matching records for that request."),
    ("كم منحة استلم أحمد المنصوري هذا العام؟",
     {"person": {"reference": "P001"}, "metrics": ["paid_count"], "period": THIS_YEAR},
     "بلغ عدد المنح المدفوعة لأحمد المنصوري هذا العام 6."),
    ("كم عدد النساء المطلقات في السجلات؟",
     {"metrics": ["distinct_people"], "filters": {"gender": "female", "tags": ["divorced"]}},
     "بلغ عدد النساء المطلقات في السجلات "),
])
def test_spoken_summary_from_rows(query, spec, expect):
    f = canned(J(**spec))
    r = agent.ask("s", query, "instant", "fake-model", complete=f)
    assert r.status == "answer"
    assert r.spoken_summary.startswith(expect)
    assert r.spoken_summary.endswith(".") and r.spoken_summary.count(".") == 1
    assert len(r.spoken_summary.split()) <= 20
    assert not re.search(r"AssistanceReq|\bP\d+\b|\b\d{4}-\d{2}-\d{2}\b", r.spoken_summary)
    assert len(f.calls) == 1


def test_spoken_summary_after_arabic_clarification():
    f = canned(J(person={"name": "سعيد"}, metrics=["paid_count"]))
    r = agent.ask("s", "كم منحة تلقى سعيد؟", "instant", "fake-model", complete=f)
    assert r.status == "clarify"
    answer = agent.choose("s", "P039")
    assert answer.spoken_summary.startswith("بلغ عدد المنح المدفوعة لسعيد")
    assert len(f.calls) == 1


def test_spoken_summary_localizes_dates_and_keeps_burn_counts_grounded():
    f = canned(J(person={"reference": "P001"}, metrics=["first_paid_date"]),
               J(metrics=["distinct_people"], filters={"tags": ["burn"]}))
    first = agent.ask("s", "When did Ahmed receive his first grant?", "instant", "fake-model", complete=f)
    assert first.spoken_summary.startswith("The first grant date for Ahmed Al Mansoori was on ")
    assert not re.search(r"\d{4}-\d{2}-\d{2}", first.spoken_summary)
    burns = agent.ask("s", "How many beneficiaries had burn cases?", "instant", "fake-model", complete=f)
    count = burns.steps["rows"][0][0]
    assert burns.spoken_summary == f"{count} beneficiaries had burn cases."



def test_repair_succeeds_once():
    f = canned('{"metrics": ["bogus"]}', J(person={"reference": "P001"}, metrics=["paid_count"]))
    r = agent.ask("s", "q", False, "fake-model", complete=f)
    assert r.status == "answer" and r.repairs == 1
    assert "invalid" in f.calls[1]["messages"][-1]["content"]


def test_repair_gives_up():
    f = canned("not json", '{"metrics": []}')
    r = agent.ask("s", "q", False, "fake-model", complete=f)
    assert r.status == "error" and r.error["stage"] == "validate" and r.repairs == 1
    assert r.steps["query_spec"] is None


def test_llm_error():
    def boom(messages, schema, thinking, model):
        raise llm.LLMError("timeout", "timeout after 120s")
    r = agent.ask("s", "q", False, "fake-model", complete=boom)
    assert r.status == "error" and r.error["stage"] == "llm" and r.error["message"].startswith("timeout")


def test_sql_call_cap():
    run = agent._Run(False)
    run.sql(lambda: 1)
    run.sql(lambda: 1)
    with pytest.raises(RuntimeError):
        run.sql(lambda: 1)


def test_list_mode_answer():
    f = canned(J(mode="list", person={"reference": "P001"}, limit=3))
    r = agent.ask("s", "q", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["row_count"] == 3 and r.steps["truncated"] is True
    assert "AssistanceReq/" in r.answer


def test_model_is_required_and_passed_through():
    f = canned(J(metrics=["paid_count"]))
    r = agent.ask("s", "q", False, None, complete=f)
    assert r.status == "error" and r.error["stage"] == "llm" and f.calls == []
    seen = []
    def spy(messages, schema, thinking, model):
        seen.append((model, thinking))
        return {"content": J(metrics=["paid_count"]), "ms": 1, "model": model, "thinking_effective": True}
    r = agent.ask("s", "q", "high", "qwen/qwen3.5-9b", complete=spy)
    assert seen == [("qwen/qwen3.5-9b", 500)] and r.model == "qwen/qwen3.5-9b"
    assert r.thinking == "high" and r.thinking_budget == 500 and r.thinking_effective is True


def test_ask_never_lists_models(monkeypatch):
    monkeypatch.setattr(llm, "loaded_models", lambda: (_ for _ in ()).throw(AssertionError("listed models")))
    f = canned(J(metrics=["paid_count"]))
    assert agent.ask("s", "q", False, "m", complete=f).status == "answer"


def test_unsupported_mode_returns_no_sql():
    f = canned(J(mode="unsupported", reason="forecasts are not available"))
    r = agent.ask("s", "predict next month", False, "fake-model", complete=f)
    assert r.status == "unsupported" and "forecasts" in r.answer
    assert r.sql_calls == 0 and r.steps["sql"] is None and r.error is None
    assert agent.SESSIONS["s"]["context"] is None


def test_unsupported_needs_reason():
    f = canned(J(mode="unsupported"), J(mode="unsupported"))
    r = agent.ask("s", "q", False, "fake-model", complete=f)
    assert r.status == "error" and r.error["stage"] == "validate"


def test_adaptive_escalates_only_when_flagged():
    seen = []
    good = J(person={"reference": "P001"}, metrics=["paid_count"])
    unsupported = J(mode="unsupported", reason="x")

    def make(first, *more):
        queue = [first, *(more or (good,))]

        def complete(messages, schema, thinking, model):
            seen.append(thinking)
            return {"content": queue.pop(0), "ms": 10, "model": model, "thinking_effective": thinking > 0,
                    "reasoning_tokens": 150 if thinking else 0}
        return complete
    r = agent.ask("s", "q", "adaptive", "m", complete=make(good))
    assert seen == [0] and not r.escalated and r.thinking == "adaptive" and r.reasoning_tokens == 0
    seen.clear()
    r = agent.ask("s", "q", "adaptive", "m", complete=make(unsupported))
    assert seen == [0, 200] and r.escalated and r.status == "answer" and r.reasoning_tokens == 150
    assert r.timing_ms["llm"] == 20
    seen.clear()
    r = agent.ask("s", "q", "adaptive", "m", complete=make(J(person={"name": "Waseem"}, metrics=["paid_count"])))
    assert seen == [0, 200] and r.escalated                  # a name with 0 matches
    seen.clear()
    empty_group = J(metrics=["paid_aed"], group_by="person", period={"mode": "absolute", "start": "2030-01-01", "end": "2030-02-01"})
    r = agent.ask("s", "q", "adaptive", "m", complete=make(empty_group))
    assert seen == [0, 200] and r.escalated                  # aggregate with group_by returned zero rows
    seen.clear()
    r = agent.ask("s", "q", "adaptive", "m", complete=make("not json", "not json", good))   # validation fails after the repair call
    assert seen[:2] == [0, 0] and 200 in seen


def test_thinking_modes_map_to_one_constant():
    assert llm.THINKING_BUDGETS == {"instant": 0, "medium": 200, "high": 500}
    assert [llm.resolve_thinking(x) for x in ("instant", "medium", "high", False, True, 0, 300, "adaptive", "50")] == \
        [0, 200, 500, 0, 500, 0, 300, "adaptive", 50]
    for bad in ("fast", 1001, -1, 1.5):
        with pytest.raises(ValueError):
            llm.resolve_thinking(bad)
