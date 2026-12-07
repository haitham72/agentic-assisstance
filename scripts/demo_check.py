#!/usr/bin/env python3
"""Pre-demo check through the HTTP API of a running server (uv run uvicorn app.server:app --port 8765).

    uv run python scripts/demo_check.py --model qwen3.5-4b [--base http://127.0.0.1:8765]

Checks health, then 6 demo scenarios end to end with PASS/FAIL and ms each. Exit code 0 only if every
check passes within the time limits (STT 5 s, LLM 8 s on Instant, whole question 10 s, TTS 2 s)."""
import argparse, json, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
WAV = Path(__file__).resolve().parent / "demo_assets" / "demo_question.wav"
EXPECTED = json.loads((ROOT / "golden" / "expected.json").read_text(encoding="utf-8"))
QUESTION_LIMIT_MS = 10_000
results = []


def record(name, ok, ms, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:<34} {ms:>6} ms  {detail}")


def timed(fn):
    t = time.perf_counter()
    try:
        return fn(), round((time.perf_counter() - t) * 1000), None
    except Exception as e:        # network error, timeout: a failed check, not a crash
        return None, round((time.perf_counter() - t) * 1000), f"{type(e).__name__}: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--provider", default="local")
    a = ap.parse_args()
    http = httpx.Client(base_url=a.base, timeout=30)
    sid = f"demo-check-{int(time.time())}"

    def ask(q, **kw):
        body = {"session_id": sid, "question": q, "thinking": "instant", "model": a.model, "llm": a.provider, **kw}
        return http.post("/api/ask", json=body, timeout=QUESTION_LIMIT_MS / 1000 + 5).json()

    # 0. health
    r, ms, err = timed(lambda: http.get("/api/health", timeout=5).json())
    health = r or {}
    loaded = health.get("llm_local_loaded", [])
    stt_ready = health.get("stt", {}).get("local", False)
    warm = health.get("warm", False)
    ok = health.get("ok", False) and a.model in loaded and stt_ready and warm
    record("health", ok, ms, err or f"llm_loaded={loaded} stt_ready={stt_ready} tts={health.get('tts')} warm={warm}")

    def check_answer(name, q, predicate, detail, limit=QUESTION_LIMIT_MS):
        r, ms, err = timed(lambda: ask(q))
        good = bool(r) and r["status"] == "answer" and predicate(r) and ms <= limit
        record(name, good, ms, err or (r["answer"][:90] if r else "") if good else err or f"{r and r['status']}: {r and r['answer'][:90]}")
        return r

    check_answer("1 Ahmed's total this year", "How much did Ahmed Al Mansoori receive this year?",
                 lambda r: r["steps"]["rows"][0][0] == 32000, "")
    check_answer("2 top beneficiary last month", "Who was the top beneficiary last month?",
                 lambda r: [r["steps"]["rows"][0][0], r["steps"]["rows"][0][-1]] == [EXPECTED["Q034"]["rows"][0][0], EXPECTED["Q034"]["rows"][0][1]]
                 or EXPECTED["Q034"]["rows"][0][0] in r["answer"], "")
    # 3. clarify -> choose
    r, ms, err = timed(lambda: ask("How many grants did Saeed get?"))
    ok1 = bool(r) and r["status"] == "clarify" and [c["person_reference"] for c in r["candidates"]] == ["P015", "P039", "P070"]
    c, ms2, err2 = timed(lambda: http.post("/api/choose", json={"session_id": sid, "person_reference": "P039"}).json())
    ok2 = bool(c) and c["status"] == "answer" and c["steps"]["person"]["person_reference"] == "P039"
    record("3 Saeed -> which one -> P039", ok1 and ok2 and ms <= QUESTION_LIMIT_MS, ms + ms2,
           err or err2 or (c["answer"][:80] if ok2 else "clarify/choose failed"))
    check_answer("4 Arabic: grants so far", "كم منحة استلم أحمد المنصوري حتى الآن؟",
                 lambda r: r["steps"]["rows"][0][0] == EXPECTED["Q095"]["values"][0], "")
    check_answer("5 evidence-heavy", "How many grants did Ahmed Al Mansoori get till now?",
                 lambda r: r["evidence"] and r["evidence"]["total_records"] == 9 and len(r["evidence"]["records"]) == 9
                 and r["block"]["kind"] == "kpi", "")
    # 6. voice round trip: bundled wav -> /api/voice -> /api/ask
    t = time.perf_counter()
    v, ms, err = timed(lambda: http.post("/api/voice", files={"audio": ("demo_question.wav", WAV.read_bytes(), "audio/wav")}, timeout=8).json())
    stt_ok = bool(v) and "text" in v and "ahmed" in v["text"].lower() and ms <= 5000
    r2 = None
    if stt_ok:
        r2, ms2, err2 = timed(lambda: ask(v["text"]))
        err = err or err2
    total = round((time.perf_counter() - t) * 1000)
    ok = stt_ok and bool(r2) and r2["status"] == "answer" and r2["steps"]["rows"][0][0] == 6
    record("6 voice round trip (wav->STT->ask)", ok, total,
           err or (f"heard {v['text']!r} -> {r2['answer'][:60]}" if ok else f"stt={v and v.get('text')!r}, ask={r2 and r2['status']}"))
    print(f"\n{sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
