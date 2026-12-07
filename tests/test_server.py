import json
import time

import pytest
from fastapi.testclient import TestClient

from app import agent, bench, llm
from app.server import app

SPECS = {   # question -> QuerySpec JSON for the 8 expected golden questions
    "How many grants did Ahmed Al Mansoori (P001) get till now?":
        {"person": {"reference": "P001"}, "metrics": ["paid_count"]},
    "What is Ahmed Al Mansoori's average interval between grants this year?":
        {"person": {"reference": "P001"}, "metrics": ["avg_gap_days"], "period": {"mode": "preset", "preset": "this_year"}},
    "Who is the top beneficiary this year?": {"metrics": ["paid_aed"], "group_by": "person", "include_top_ties": True,
                                              "period": {"mode": "preset", "preset": "this_year"}},
    "Who benefited the most this month?": {"metrics": ["paid_aed"], "group_by": "person", "include_top_ties": True,
                                           "period": {"mode": "preset", "preset": "this_month"}},
    "Who received the most assistance last year?": {"metrics": ["paid_aed"], "group_by": "person", "include_top_ties": True,
                                                    "period": {"mode": "preset", "preset": "last_year"}},
    "Who was the top beneficiary last month?": {"metrics": ["paid_aed"], "group_by": "person", "include_top_ties": True,
                                                "period": {"mode": "preset", "preset": "last_month"}},
    "How many grants did Sara Al Hashimi get?": {"person": {"name": "Sara Al Hashimi"}, "metrics": ["paid_count"]},
    "How many grants did Saeed get this year?": {"person": {"name": "Saeed"}, "metrics": ["paid_count"],
                                                 "period": {"mode": "preset", "preset": "this_year"}},
}
CALLS = []


def fake_complete(messages, schema, thinking, model, timeout=120):
    CALLS.append((model, thinking))
    question = messages[-1]["content"].split("\n\nContext:")[0]
    return {"content": json.dumps({"person": None, "period": {"mode": "preset", "preset": "all_time"}, **SPECS[question]}), "reasoning": "", "model": model, "ms": 3,
            "thinking_effective": bool(thinking), "reasoning_tokens": 0, "usage": {}}


EIGHT = ["Q001", "Q011", "Q031", "Q032", "Q033", "Q034", "Q098", "Q101"]


@pytest.fixture
def eight(monkeypatch):
    """Restrict the bench to the 8 questions the fake LLM knows."""
    full = bench.load_expected()
    monkeypatch.setattr(bench, "load_expected", lambda: {k: full[k] for k in EIGHT})


@pytest.fixture
def client(db, monkeypatch, tmp_path):
    agent.SESSIONS.clear()
    bench.RUNS.clear()
    CALLS.clear()
    monkeypatch.setattr(llm, "complete_json", fake_complete)
    monkeypatch.setattr(llm, "loaded_models", lambda: (["m-small", "m-big"], True))
    monkeypatch.setattr(bench, "REPORTS", tmp_path)
    return TestClient(app)


def test_model_endpoint(client, monkeypatch):
    monkeypatch.setattr(llm, "cloud_available", lambda: True)
    assert client.get("/api/model").json() == {"lm_studio_ok": True, "active": "m-small", "loaded": ["m-small", "m-big"],
                                               "cloud_model": "codex-cli", "cloud_ok": True}
    monkeypatch.setattr(llm, "loaded_models", lambda: ([], False))
    j = client.get("/api/model").json()
    assert j["lm_studio_ok"] is False and j["active"] is None and j["loaded"] == []


def test_root_placeholder_or_page(client):
    assert client.get("/").status_code == 200


ASK_KEYS = {"status", "answer", "candidates", "steps", "sql_calls", "repairs", "timing_ms", "model", "thinking", "error"}
STEP_KEYS = {"query_spec", "person", "resolved_period", "sql", "params", "columns", "rows", "row_count", "truncated"}


def test_ask_answer_shape(client):
    r = client.post("/api/ask", json={"session_id": "a", "question": "How many grants did Ahmed Al Mansoori (P001) get till now?",
                                      "thinking": False, "model": "m-small"}).json()
    assert ASK_KEYS <= set(r) and set(r["steps"]) == STEP_KEYS
    assert r["status"] == "answer" and r["steps"]["rows"] == [[9]] and r["model"] == "m-small" and r["error"] is None
    assert set(r["timing_ms"]) == {"llm", "db", "total"}
    assert CALLS == [("m-small", False)]


def test_ask_requires_model(client):
    r = client.post("/api/ask", json={"session_id": "a", "question": "q", "thinking": False}).json()
    assert r["status"] == "error" and r["error"]["stage"] == "llm" and "model is required" in r["error"]["message"]



def test_clarify_choose_reset(client):
    r = client.post("/api/ask", json={"session_id": "s", "question": "How many grants did Saeed get this year?",
                                      "thinking": False, "model": "m-big"}).json()
    assert r["status"] == "clarify" and len(r["candidates"]) == 3
    assert set(r["candidates"][0]) == {"person_reference", "name_en", "name_ar", "occupation", "registered_at", "total_paid_aed"}
    c = client.post("/api/choose", json={"session_id": "s", "person_reference": "P039"}).json()
    assert c["status"] == "answer" and c["steps"]["person"]["person_reference"] == "P039" and c["model"] == "m-big"
    assert client.post("/api/reset", json={"session_id": "s"}).json() == {"ok": True}
    assert client.post("/api/choose", json={"session_id": "s", "person_reference": "P039"}).json()["status"] == "error"


def test_questions_endpoint(client):
    j = client.get("/api/questions").json()
    assert j["total"] == 101 and j["with_expected"] == len(bench.load_expected()) >= 8
    q = next(q for q in j["questions"] if q["id"] == "Q001")
    assert q == {"id": "Q001", "question": q["question"], "has_expected": True, "follow_up_of": None}


def wait(client, run_id):
    for _ in range(200):
        j = client.get(f"/api/bench/{run_id}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("bench did not finish")


def test_holdout_paraphrases_reuse_the_oracle(monkeypatch, tmp_path):
    monkeypatch.setattr(bench, "GOLDEN", tmp_path)
    original = {"kind": "value", "values": [7]}
    inline = {"kind": "value", "values": [3]}
    (tmp_path / "expected.json").write_text(json.dumps({"Q1": original}))
    (tmp_path / "holdout.json").write_text(json.dumps([
        {"id": "H1", "question": "A paraphrase", "paraphrase_of": "Q1"},
        {"id": "H2", "question": "And then?", "follow_up_of": "H1", "expected": inline},
    ]))
    questions, expected = bench.load_holdout()
    assert expected == {"H1": original, "H2": inline}
    assert bench.plan(["H2"], questions) == [["H1", "H2"]]


def test_bench_matrix_end_to_end(client, eight, tmp_path, monkeypatch):
    # the fake needs the real golden wording for Q011
    import app.bench as b
    qs = b.load_questions()
    for q in qs:
        if q["id"] == "Q011":
            SPECS[q["question"]] = SPECS["What is Ahmed Al Mansoori's average interval between grants this year?"]
    rid = client.post("/api/bench", json={"count": None, "seed": 1, "models": None, "thinking": [False, True]}).json()["run_id"]
    j = wait(client, rid)
    assert j["status"] == "done" and j["seed"] == 1 and j["count"] is None
    assert [(c["model"], c["thinking_budget"]) for c in j["combos"]] == [
        ("m-small", 0), ("m-small", 500), ("m-big", 0), ("m-big", 500)]
    assert all(c["status"] == "done" and c["passed"] == 8 == c["total"] and c["report_path"] for c in j["combos"])
    assert len(j["results"]) == 32 and all(r["pass"] and r["reason"] == "ok" for r in j["results"])
    assert {"model", "thinking_budget", "id", "question", "pass", "reason", "expected_summary",
            "actual_answer", "ms", "sql_calls"} <= set(j["results"][0])
    assert j["summary_path"].endswith("_matrix_8q.md")
    summary = next(tmp_path.glob("*_matrix_8q.md")).read_text()
    assert "| m-small | 0 |" in summary and "| m-small | 500 |" in summary and "PASS" in summary and "| Q101 |" in summary
    assert "Avg reasoning tokens" in summary and "Wrong numbers" in summary
    reports = client.get("/api/reports").json()
    assert len(reports) == 4 and {"name", "model", "thinking_budget", "score", "created"} == set(reports[0])
    assert all("_think-" in r["name"] for r in reports)
    assert reports[0]["score"] == "8/8"
    md = client.get(f"/api/reports/{reports[0]['name']}")
    assert md.headers["content-type"].startswith("text/markdown") and "## Summary" in md.text
    assert client.get("/api/reports/..%2Fx.md").status_code in (400, 404)
    assert client.get("/api/bench/nope").status_code == 404


def test_bench_models_listed_once_and_explicit_models(client, eight, monkeypatch):
    n = []
    monkeypatch.setattr(llm, "loaded_models", lambda: (n.append(1), (["a"], True))[1])
    rid = client.post("/api/bench", json={"count": 2, "seed": 3, "models": None, "thinking": [False]}).json()["run_id"]
    wait(client, rid)
    assert len(n) == 1
    rid = client.post("/api/bench", json={"count": 2, "seed": 3, "models": ["x"], "thinking": [False]}).json()["run_id"]
    wait(client, rid)
    assert len(n) == 1


def test_selection_is_deterministic():
    exp = {f"Q{i:03d}": {} for i in range(1, 31)}
    a = bench.select(10, 42, expected=exp)
    assert a == bench.select(10, 42, expected=exp) and len(a) == 10
    assert a != bench.select(10, 43, expected=exp)
    assert bench.select(None, 1, expected=exp) == sorted(exp)


def test_follow_up_brings_its_parent():
    qs = [{"id": "Q1", "follow_up_of": None}, {"id": "Q2", "follow_up_of": "Q1"}, {"id": "Q3", "follow_up_of": "Q2"}]
    assert bench.plan(["Q3"], qs) == [["Q1", "Q2", "Q3"]]
    assert bench.plan(["Q1", "Q2"], qs) == [["Q1"], ["Q1", "Q2"]]


def test_wrong_numbers_counted_separately(client, eight, monkeypatch):
    def liar(messages, schema, thinking, model, timeout=120):
        q = messages[-1]["content"].split("\n\nContext:")[0]
        if q.startswith("How many grants did Ahmed Al Mansoori (P001)"):        # Q001: confident wrong number
            return fake_complete(messages, schema, thinking, model)["content"] and {
                "content": json.dumps({"person": {"reference": "P001"}, "metrics": ["paid_aed"],
                                       "period": {"mode": "preset", "preset": "all_time"}}),
                "model": model, "ms": 1, "thinking_effective": False}
        if q.startswith("Who is the top beneficiary this year"):                  # honest "can't"
            return {"content": json.dumps({"mode": "unsupported", "reason": "x", "person": None, "metrics": [],
                                           "period": {"mode": "preset", "preset": "all_time"}}),
                    "model": model, "ms": 1, "thinking_effective": False}
        return fake_complete(messages, schema, thinking, model)
    monkeypatch.setattr(llm, "complete_json", liar)
    rid = client.post("/api/bench", json={"count": None, "seed": 1, "models": ["m"], "thinking": [False]}).json()["run_id"]
    j = wait(client, rid)
    c = j["combos"][0]
    assert c["wrong_numbers"] == 1 and c["passed"] == 6
    reasons = {r["id"]: r["reason"] for r in j["results"]}
    assert reasons["Q001"] == "wrong_value" and reasons["Q031"] == "unsupported"


def test_contains_row_comparator():
    from app.compare import compare
    exp = {"kind": "contains_row", "rows": [["cash", 27.01]]}
    assert compare(exp, [["medical", 5, 10.0], ["cash", 100, 27.009]])[0]
    assert not compare(exp, [["cash", 100, 28.0]])[0]


def test_comparator_ignores_column_order_inside_a_row():
    from app.compare import compare
    assert compare({"kind": "rows", "rows": [["cash", 4, 10000]]}, [["cash", 10000, 4]])[0]
    assert compare({"kind": "value", "values": [1, 2]}, [[2, 1]])[0]
    assert not compare({"kind": "rows", "rows": [["cash", 4]]}, [["cash", 5]])[0]
    assert not compare({"kind": "rows", "rows": [["a", 1], ["b", 2]]}, [["b", 2], ["a", 1]])[0]   # row order still matters
    assert compare({"kind": "rows_unordered", "rows": [["a", 1], ["b", 2]]}, [["b", 2], ["a", 1]])[0]
    assert not compare({"kind": "rows_unordered", "rows": [["a", 1], ["a", 1]]}, [["a", 1], ["b", 2]])[0]


def test_bench_thinking_modes_budgets_adaptive_and_parallel(client, eight, tmp_path):
    rid = client.post("/api/bench", json={"count": 3, "seed": 5, "models": ["m-small", "m-big"],
                                          "thinking": ["instant", "medium", "high"], "parallel_models": True}).json()["run_id"]
    j = wait(client, rid)
    assert [c["thinking_budget"] for c in j["combos"]] == [0, 200, 500, 0, 200, 500] and j["parallel_models"] is True
    assert "latency measured under contention" in next(tmp_path.glob("*_matrix_3q.md")).read_text()
    rid = client.post("/api/bench", json={"count": 3, "seed": 5, "models": ["m-small"], "thinking_budgets": [0, "adaptive", 100]}).json()["run_id"]
    j = wait(client, rid)
    assert [c["thinking_budget"] for c in j["combos"]] == [0, "adaptive", 100]
    assert j["combos"][1]["escalation_rate"] == 0.0 and j["combos"][1]["avg_reasoning_tokens"] == 0
    assert client.post("/api/bench", json={"thinking": ["fast"]}).status_code == 422
    assert client.post("/api/bench", json={"thinking_budgets": [5000]}).status_code == 422


def test_ask_accepts_modes_budget_and_old_bool(client):
    base = {"session_id": "t", "question": "How many grants did Ahmed Al Mansoori (P001) get till now?", "model": "m-small"}
    for extra, expect in [({}, ("instant", 0)), ({"thinking": "medium"}, ("medium", 200)), ({"thinking": True}, ("high", 500)),
                          ({"thinking": False}, ("instant", 0)), ({"thinking_budget": 300}, ("300", 300)),
                          ({"thinking_budget": "adaptive"}, ("adaptive", "adaptive"))]:
        r = client.post("/api/ask", json={**base, **extra}).json()
        assert r["status"] == "answer" and (r["thinking"], r["thinking_budget"]) == expect, extra
        assert "reasoning_tokens" in r
    assert client.post("/api/ask", json={**base, "thinking": "fast"}).status_code == 422


def test_budget_forcing_streams_then_stops(monkeypatch):
    """Mock LM Studio: the budget aborts the reasoning stream, then ONE no-thinking call carries the notes."""
    import httpx
    posts = []

    def handler(request):
        body = json.loads(request.content)
        posts.append(body)
        if body.get("stream"):
            chunks = [{"choices": [{"delta": {"reasoning_content": f"t{i} "}}]} for i in range(50)]
            data = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            return httpx.Response(200, content=data.encode(), headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{\"ok\": 1}"}}], "usage": {}})
    monkeypatch.setattr(llm, "_client", httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]
    out = llm.complete_json(msgs, {}, 10, "m")
    assert out["reasoning_tokens"] == 10 and out["content"] == "{\"ok\": 1}" and len(posts) == 2
    assert posts[0]["stream"] is True and "reasoning_effort" not in posts[0]
    assert posts[1]["reasoning_effort"] == "none" and "Your notes so far" in posts[1]["messages"][-1]["content"]
    assert "t0 t1" in posts[1]["messages"][-1]["content"] and msgs[-1]["content"] == "q"
    posts.clear()
    out = llm.complete_json(msgs, {}, "instant", "m")
    assert out["reasoning_tokens"] == 0 and len(posts) == 1 and posts[0]["reasoning_effort"] == "none" and posts[0]["seed"] == 42

    def finishes_early(request):
        body = json.loads(request.content)
        chunks = [{"choices": [{"delta": {"reasoning_content": "a"}}]}, {"choices": [{"delta": {"reasoning_content": "b"}}]},
                  {"choices": [{"delta": {"content": "{\"x\": 2}"}}]}]
        return httpx.Response(200, content="".join(f"data: {json.dumps(c)}\n\n" for c in chunks).encode())
    monkeypatch.setattr(llm, "_client", httpx.Client(base_url="http://x", transport=httpx.MockTransport(finishes_early)))
    out = llm.complete_json(msgs, {}, 500, "m")
    assert out["content"] == "{\"x\": 2}" and out["reasoning_tokens"] == 2          # no second call needed
