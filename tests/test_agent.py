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
    # a name with 0 matches escalates, but the retry has 1 SQL call left (lookup + query needs 2): first answer kept
    assert seen == [0, 200] and not r.escalated and r.status == "not_found" and r.sql_calls <= agent.MAX_SQL_CALLS
    seen.clear()
    empty_group = J(metrics=["paid_aed"], group_by="person", period={"mode": "absolute", "start": "2030-01-01", "end": "2030-02-01"})
    r = agent.ask("s", "q", "adaptive", "m", complete=make(empty_group, empty_group))
    assert seen == [0, 200] and r.escalated and r.sql_calls == 2   # zero grouped rows: retry used the 2nd (last) call
    seen.clear()
    r = agent.ask("s", "q", "adaptive", "m", complete=make("not json", "not json", good))   # validation fails after the repair call
    assert seen[:2] == [0, 0] and 200 in seen


def test_adaptive_retry_shares_the_questions_sql_cap(monkeypatch):
    """The 2-call cap is per QUESTION: an escalated retry never makes more data queries than the first try left,
    and the reported sql_calls is the true total (People Assistance hard rule)."""
    real = []
    orig = agent._Run.sql

    def counting(self, fn, *a, **k):
        out = orig(self, fn, *a, **k)
        real.append(fn.__name__)
        return out
    monkeypatch.setattr(agent._Run, "sql", counting)
    queue = [J(person={"name": "Waseem"}, metrics=["paid_count"]), J(person={"reference": "P001"}, metrics=["paid_count"])]

    def complete(messages, schema, thinking, model):
        return {"content": queue.pop(0), "ms": 1, "model": model, "thinking_effective": thinking > 0}
    r = agent.ask("s-cap", "how much did Waseem get", "adaptive", "m", complete=complete)
    assert len(real) <= agent.MAX_SQL_CALLS and r.sql_calls == len(real)


def test_thinking_modes_map_to_one_constant():
    assert llm.THINKING_BUDGETS == {"instant": 0, "medium": 200, "high": 500}
    assert [llm.resolve_thinking(x) for x in ("instant", "medium", "high", False, True, 0, 300, "adaptive", "50")] == \
        [0, 200, 500, 0, 500, 0, 300, "adaptive", 50]
    for bad in ("fast", 1001, -1, 1.5):
        with pytest.raises(ValueError):
            llm.resolve_thinking(bad)


@pytest.mark.parametrize("question, model_gender, expected", [
    ("how many male widows", "female", "male"),          # explicit word beats the model's flip
    ("كم عدد الأرامل الرجال", "female", "male"),
    ("how many women got cash", None, "female"),
    ("how many widows", None, None),                     # no gender word: keep the model's spec
    ("how many widows", "female", "female"),
    ("men and women with medical help", "male", "male"),  # both named: leave as is
    ("how many widows lost their husbands in accidents", None, None),   # relationship word: no gender forced
    ("mothers whose sons are sick", None, None),
])
def test_literal_gender_overrides_model(question, model_gender, expected):
    filters = {"tags": ["widowed"]} | ({"gender": model_gender} if model_gender else {})
    f = canned(J(metrics=["distinct_people"], filters=filters))
    r = agent.ask("s", question, False, "fake-model", complete=f)
    assert r.status == "answer"
    assert r.steps["query_spec"].get("filters", {}).get("gender") == expected


Y2025 = {"mode": "calendar_year", "year": 2025}


def test_people_combined_one_lookup_and_category_list():
    f = canned(J(people=[{"name": "Ahmed Al Mansoori"}, {"reference": "P002"}], metrics=["paid_aed", "paid_count"],
                 period=Y2025, filters={"category": ["cash", "medical"]}))
    r = agent.ask("s", "how much did Ahmed Al Mansoori and P002 get together", False, "fake-model", complete=f)
    assert r.status == "answer" and r.sql_calls == 2                       # ONE lookup for both names + the query
    assert r.steps["rows"] == [[10000, 2]] and r.steps["person"] is None
    assert [p["person_reference"] for p in r.steps["people"]] == ["P001", "P002"]
    assert "Ahmed Al Mansoori and Fatima Al Zaabi (P001, P002)" in r.answer and "cash + medical" in r.answer
    assert agent.SESSIONS["s"]["context"]["person_reference"] is None      # the group lives in query_spec.people


def test_people_by_person_keeps_named_people_with_no_records():
    f = canned(J(people=[{"reference": "P001"}, {"reference": "P002"}], metrics=["paid_aed"], period=Y2025, group_by="person"))
    r = agent.ask("s", "compare P001 and P002 in 2025", False, "fake-model", complete=f)
    assert r.status == "answer" and [row[0] for row in r.steps["rows"]] == ["P001", "P002"]
    assert r.steps["rows"][1][2] == 0 and "Fatima Al Zaabi (P002): paid AED 0" in r.answer


def test_people_clarify_then_choose_then_not_found():
    f = canned(J(people=[{"reference": "P001"}, {"name": "Saeed"}], metrics=["paid_aed"], period=Y2025, group_by="category"))
    r = agent.ask("s", "P001 and Saeed by category in 2025", False, "fake-model", complete=f)
    assert r.status == "clarify" and r.sql_calls == 1 and {c["person_reference"] for c in r.candidates} == {"P015", "P039", "P070"}
    r2 = agent.choose("s", "P015")
    assert r2.status == "answer" and r2.sql_calls == 2
    assert [p["person_reference"] for p in r2.steps["people"]] == ["P001", "P015"]
    f = canned(J(people=[{"reference": "P001"}, {"name": "Nobody Here"}], metrics=["paid_aed"]))
    r3 = agent.ask("t", "P001 and Nobody Here", False, "fake-model", complete=f)
    assert r3.status == "not_found" and "Nobody Here" in r3.answer


def test_people_schema_rules():
    from app.schema import QuerySpec
    base = {"person": None, "metrics": ["paid_aed"], "period": {"mode": "preset", "preset": "all_time"}}
    one = QuerySpec.model_validate(base | {"people": [{"reference": "P001"}], "filters": {"category": ["cash"]}})
    assert one.person.reference == "P001" and one.people == [] and one.filters.category == "cash"
    both = QuerySpec.model_validate(base | {"person": {"reference": "P001"}, "people": [{"reference": "P002"}, {"reference": "P001"}]})
    assert both.person.reference == "P001" and [p.reference for p in both.people] == ["P002"]   # agent merges
    with pytest.raises(ValueError):
        QuerySpec.model_validate(base | {"mode": "gaps", "metrics": [], "people": [{"reference": "P001"}, {"reference": "P002"}]})


def test_person_and_people_naming_the_same_person_runs_as_one_person():
    f = canned(J(person={"reference": "P001"}, people=[{"name": "Ahmed Al Mansoori"}], metrics=["paid_count"], period=THIS_YEAR))
    r = agent.ask("s", "How many grants did Ahmed Al Mansoori (P001) get?", False, "fake-model", complete=f)
    assert r.status == "answer" and r.sql_calls == 2 and r.steps["rows"] == [[6]]
    assert r.steps["person"] == {"person_reference": "P001", "name_en": "Ahmed Al Mansoori"}
    assert agent.SESSIONS["s"]["context"]["person_reference"] == "P001"      # follow-ups keep the single person


def test_invented_extra_next_to_person_is_dropped():
    f = canned(J(person={"name": "Ahmed Al Mansoori"}, people=[{"name": "Ahmed Al Mansoori"}, {"reference": "P017"}],
                 metrics=["paid_count"], period=THIS_YEAR))
    r = agent.ask("s", "How many grants did Ahmed Al Mansoori get this year?", False, "fake-model", complete=f)
    assert r.steps["person"]["person_reference"] == "P001" and not r.steps.get("people")
    assert r.steps["query_spec"].get("group_by", "none") == "none" and r.steps["rows"] == [[6]]


@pytest.mark.parametrize("question, people, expected_person, expected_people", [
    ("Show Ahmed Al Mansoori's grants this year", [{"name": "Ahmed Al Mansoori"}, {"reference": "P017"}], "P001", None),  # P017 invented
    ("How much did P001 and P003 get?", [{"reference": "P001"}, {"reference": "P003"}], None, ["P001", "P003"]),
    ("How much did Ahmad and Fatma get?", [{"name": "Ahmed Al Mansoori"}, {"name": "Fatima Al Zaabi"}], None, ["P001", "P002"]),
    ("Who benefited the most this month?", [{"name": "Who"}, {"name": "benefited"}, {"name": "the"}, {"name": "most"}], None, None),
])
def test_people_must_be_grounded_in_the_question(question, people, expected_person, expected_people):
    f = canned(J(people=people, metrics=["paid_count"], period=THIS_YEAR))
    r = agent.ask("s", question, False, "fake-model", complete=f)
    assert r.status == "answer"
    if expected_person:
        assert r.steps["person"]["person_reference"] == expected_person and not r.steps.get("people")
    elif expected_people is None:                                   # junk "names" dropped: everyone
        assert r.steps["person"] is None and not r.steps.get("people") and not r.steps["query_spec"].get("people")
    else:
        assert [p["person_reference"] for p in r.steps["people"]] == expected_people


def test_compare_with_people_means_one_row_per_person():
    f = canned(J(people=[{"name": "Ahmed Al Mansoori"}, {"name": "Fatima Al Zaabi"}], metrics=["paid_aed"],
                 period=Y2025, filters={"category": ["cash", "medical"]}))
    r = agent.ask("s", "Compare how much Ahmed Al Mansoori and Fatima Al Zaabi received", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["query_spec"]["group_by"] == "person"
    assert [row[0] for row in r.steps["rows"]] == ["P001", "P002"] and r.steps["rows"][1][2] == 0


def test_several_people_default_to_one_row_each():
    f = canned(J(people=[{"reference": "P007"}, {"reference": "P008"}], metrics=["paid_count"], period=THIS_YEAR))
    r = agent.ask("s", "how many grants did P007 and P008 get this year", False, "fake-model", complete=f)
    assert r.steps["query_spec"]["group_by"] == "person" and sorted(row[0] for row in r.steps["rows"]) == ["P007", "P008"]


CTX = {"person_reference": "P001", "name_en": "Ahmed Al Mansoori", "query_spec": {}}


@pytest.mark.parametrize("question, follow_up", [
    ("And how many did he get last year?", True),          # the four golden follow-ups
    ("What about this year only?", True),
    ("What was his interval this year?", True),
    ("And for medical only?", True),
    ("and last year?", True),
    ("How much did Ahmed get in 2024?", True),             # names the previous person
    ("What did P001 get?", True),
    ("وماذا عن العام الماضي؟", True),
    ("كم منحة حصل عليها هو هذا العام؟", True),
    ("كم عدد منحه هذا العام؟", True),                       # possessive suffix
    ("how many divorced women are there", False),         # fresh questions
    ("Who got the most this year?", False),
    ("Break down paid totals by category for 2025", False),
    ("How many grants did Saeed get this year?", False),
    ("كم عدد الأرامل؟", False),
])
def test_is_follow_up(question, follow_up):
    assert agent.is_follow_up(question, CTX) is follow_up
    assert agent.is_follow_up(question, None) is False


def test_fresh_question_does_not_see_previous_person():
    f = canned(J(person={"reference": "P001"}, metrics=["paid_count"], period=THIS_YEAR),
               J(metrics=["distinct_people"], filters={"gender": "female", "tags": ["divorced"]}),
               J(person={"reference": "P001"}, metrics=["paid_count"], period={"mode": "preset", "preset": "last_year"}))
    agent.ask("s", "How many grants did Ahmed Al Mansoori get this year?", False, "fake-model", complete=f)
    agent.ask("s", "how many divorced women are there", False, "fake-model", complete=f)
    assert "Context:" not in f.calls[1]["messages"][-1]["content"]          # fresh: bare question
    agent.ask("s", "And how many did he get last year?", False, "fake-model", complete=f)
    assert "previous person = none" in f.calls[2]["messages"][-1]["content"]   # follow-up of the last answer (everyone)


@pytest.mark.parametrize("question, chat", [
    ("hi", True), ("Hello there!", True), ("thanks", True), ("good morning", True), ("test", True),
    ("مرحبا", True), ("السلام عليكم", True), ("شكراً", True),
    ("hi, how many grants did Ahmed get?", False), ("how many grants", False), ("كم منحة", False),
])
def test_small_talk_answers_without_llm_or_sql(question, chat):
    f = canned(J(metrics=["paid_count"]))
    r = agent.ask("s", question, False, "fake-model", complete=f)
    if chat:
        assert r.status == "chat" and r.sql_calls == 0 and not f.calls and r.spoken_summary
        assert bool(re.search(r"[ء-ي]", r.answer)) == bool(re.search(r"[ء-ي]", question))
    else:
        assert r.status == "answer" and len(f.calls) == 1


# Audit regressions: grounding, group_by direction, follow-up replacement, gender modifiers.
@pytest.mark.parametrize("question", [
    "How many women received medical help this year?",                 # invented name, English
    "كم عدد النساء اللواتي حصلن على مساعدة طبية هذا العام؟",           # invented name, Arabic
])
def test_invented_person_is_dropped(question):
    f = canned(J(people=[{"name": "Saeed"}], metrics=["distinct_people"], filters={"category": "medical"}))
    r = agent.ask("s", question, False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["person"] is None and not r.steps.get("people")


def test_name_grounding_is_whole_word_sound_alike_and_reads_arabic():
    from app.schema import PersonName
    assert not agent._grounded(PersonName(name="Ali"), "Which beneficiaries qualify for office help?")
    assert not agent._grounded(PersonName(name="Hind"), "who is behind on payments")
    assert agent._grounded(PersonName(name="Khadeeja"), "how much did khadija get")       # spelling variant
    assert agent._grounded(PersonName(name="Rashed"), "how many grants did we give roshet")  # speech-to-text variant
    assert agent._grounded(PersonName(name="Saeed"), "كم استلم سعيد هذا العام؟")           # transliterated name
    assert not agent._grounded(PersonName(name="Saeed"), "كم استلم علي هذا العام؟")


def test_misheard_name_offers_did_you_mean_then_choose():
    from app import people
    assert people.sound_key("roshet") == people.sound_key("Rashed") == people.sound_key("rashid") == "rst"
    assert people.sound_key("Mohammed") == people.sound_key("muhammad")
    f = canned(J(person={"name": "Roshet"}, metrics=["paid_count"]))
    r = agent.ask("s", "how many grants did we give roshet", False, "fake-model", complete=f)
    assert r.status == "clarify" and "Did you mean" in r.answer and r.sql_calls == 1   # names matched in Python, 1 query
    assert r.candidates and all(c["name_en"].startswith("Rashid") for c in r.candidates)
    r2 = agent.choose("s", r.candidates[0]["person_reference"])
    assert r2.status == "answer" and r2.steps["person"]["person_reference"] == r.candidates[0]["person_reference"]
    f = canned(J(people=[{"reference": "P001"}, {"name": "Roshet"}], metrics=["paid_aed"]))
    r = agent.ask("t", "P001 and roshet", False, "fake-model", complete=f)
    assert r.status == "clarify" and "Did you mean" in r.answer and r.sql_calls == 1   # names matched in Python, 1 query
    f = canned(J(person={"name": "Zzyzx Qwerty"}, metrics=["paid_count"]))
    assert agent.ask("u", "how much did zzyzx qwerty get", False, "fake-model", complete=f).status == "not_found"


def test_combined_wording_forces_one_figure_and_breakdown_is_kept():
    f = canned(J(people=[{"reference": "P001"}, {"reference": "P002"}], metrics=["paid_aed"], period=Y2025, group_by="person"))
    r = agent.ask("s", "What is the combined total that P001 and P002 got in 2025?", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["query_spec"].get("group_by", "none") == "none" and len(r.steps["rows"]) == 1
    f = canned(J(people=[{"reference": "P001"}, {"reference": "P002"}], metrics=["paid_aed"], period=Y2025, group_by="category"))
    r = agent.ask("s", "Break down what P001 and P002 received by category in 2025", False, "fake-model", complete=f)
    assert r.steps["query_spec"]["group_by"] == "category"


def test_new_name_in_follow_up_replaces_the_context_person():
    agent.ask("s", "How much did P001 get in 2025?", False, "fake-model",
              complete=canned(J(person={"reference": "P001"}, metrics=["paid_aed"], period=Y2025)))
    f = canned(J(person={"reference": "P001"}, people=[{"reference": "P002"}], metrics=["paid_aed"], period=Y2025))
    r = agent.ask("s", "what about P002?", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["person"]["person_reference"] == "P002" and not r.steps.get("people")
    f = canned(J(person={"reference": "P002"}, people=[{"reference": "P001"}], metrics=["paid_aed"], period=Y2025))
    r = agent.ask("s", "compare her with P001", False, "fake-model", complete=f)          # pronoun keeps the context person
    assert [p["person_reference"] for p in r.steps["people"]] == ["P002", "P001"]


def test_group_follow_up_context_lists_the_people():
    from app.prompt import user_message
    ctx = {"person_reference": None, "name_en": None,
           "query_spec": {"people": [{"reference": "P001"}, {"reference": "P002"}], "metrics": ["paid_aed"]}}
    assert "previous people = " in user_message("what about medical only?", ctx) and "P002" in user_message("x", ctx)


@pytest.mark.parametrize(("question", "model_gender", "expected"), [
    ("How many widows care for male children?", "female", "female"),     # "male" describes the children
    ("كم عدد الأرامل لديهن أبناء ذكور؟", None, None),
    ("How many woman-headed households got rent help?", None, "female"),  # singular forms count
    ("كم امرأة حصلت على مساعدة؟", "male", "female"),
    ("How many men got cash help?", None, "male"),
])
def test_gender_modifiers_and_singular_forms(question, model_gender, expected):
    from app.schema import QuerySpec
    spec = QuerySpec.model_validate(json.loads(J(metrics=["distinct_people"],
                                                 filters={"gender": model_gender} if model_gender else {})))
    assert agent._literal_gender(question, spec).filters.gender == expected


def test_model_corrected_name_is_kept_when_the_question_names_someone():
    # Speech-to-text heard "Roshet"; the model wrote "Rashid" in the people key: a name WAS said, so it stays.
    f = canned(J(people=[{"name": "Rashid Al Ketbi"}], metrics=["paid_count"]))
    r = agent.ask("s", "how many grants did we give roshet al ketbe", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["person"]["name_en"] == "Rashid Al Ketbi"


def test_follow_up_context_person_in_people_key_is_kept():
    # 4B on "What was his interval?" moved the context person into people: [name, reference] of the same person.
    agent.ask("s", "How many grants did Ahmed Al Mansoori (P001) get?", False, "fake-model",
              complete=canned(J(person={"reference": "P001"}, metrics=["paid_count"])))
    f = canned(J(people=[{"name": "Ahmed Al Mansoori"}, {"reference": "P001"}], metrics=["avg_gap_days"],
                 period={"mode": "preset", "preset": "this_year"}, group_by="person"))
    r = agent.ask("s", "What was his interval this year?", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["person"]["person_reference"] == "P001" and len(r.steps["rows"]) == 1


def test_did_you_mean_weights_first_name_and_tolerates_one_sound():
    from app import people
    names = {r: en for r, en, _ in people.directory()}
    assert [names[r] for r in people.suggest("Roshan")] == ["Rashid Al Ketbi", "Rashid Al Muhairi", "Rashid Al Muhairi"]
    assert names[people.suggest("Khaled")[0]] == "Khalid Al Suwaidi"          # first-name match ranks first
    for word in ("much", "month", "most", "amount", "over", "from", "there", "behind", "qualify", "على"):
        assert agent._question_names(f"how {word} this year") == []           # common words never count as a name
    f = canned(J(person={"name": "Roshan"}, metrics=["paid_count"]))
    r = agent.ask("s", "how many grants did we give roshan", False, "fake-model", complete=f)
    assert r.status == "clarify" and {c["name_en"] for c in r.candidates} == {"Rashid Al Ketbi", "Rashid Al Muhairi"}


def test_follow_up_naming_nobody_keeps_the_previous_group_or_person():
    f = canned(J(people=[{"reference": "P001"}, {"reference": "P002"}], metrics=["paid_aed"], period=Y2025))
    agent.ask("s", "Compare what P001 and P002 got in 2025", False, "fake-model", complete=f)
    med = lambda: canned(J(metrics=["paid_aed"], period=Y2025, filters={"category": "medical"}))  # model dropped them
    r = agent.ask("s", "what about medical only?", False, "fake-model", complete=med())
    assert [p["person_reference"] for p in r.steps["people"]] == ["P001", "P002"]
    r = agent.ask("s", "what about everyone?", False, "fake-model", complete=med())         # explicit widening
    assert not r.steps.get("people") and r.steps["person"] is None
    agent.ask("t", "How much did P001 get in 2025?", False, "fake-model",
              complete=canned(J(person={"reference": "P001"}, metrics=["paid_aed"], period=Y2025)))
    r = agent.ask("t", "and for medical only?", False, "fake-model", complete=med())
    assert r.steps["person"]["person_reference"] == "P001"


def test_slot_words_are_never_a_person():
    for name in ("medical", "women", "this month", "نساء"):
        f = canned(J(person={"name": name}, metrics=["paid_count"]))
        r = agent.ask("s", f"how many grants for {name}", False, "fake-model", complete=f)
        assert r.status == "answer" and r.steps["person"] is None


def test_misheard_full_name_is_auto_matched_with_a_note():
    f = canned(J(person={"name": "Roshet Al Ketbe"}, metrics=["paid_count"]))
    r = agent.ask("s", "how many grants did roshet al ketbe get", False, "fake-model", complete=f)
    assert r.status == "answer" and r.steps["person"]["person_reference"] == "P013" and r.sql_calls == 2
    assert r.answer.startswith("Closest match: 'Roshet Al Ketbe' = Rashid Al Ketbi (P013).")
    assert r.spoken_summary.startswith("Closest match: Rashid Al Ketbi.")
    f = canned(J(person={"name": "Rashed Al Muhairi"}, metrics=["paid_count"]))           # two identical names: ask
    assert agent.ask("t", "rashed al muhairi", False, "fake-model", complete=f).status == "clarify"
