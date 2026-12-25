"""Hosted mode: OpenAI + Google only, the daily cap, the rate limit, upload limits and Google failures.
Every provider is a fake transport; nothing here reaches the network."""
import base64
import io
import json
import math
import struct
import subprocess
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from app import agent, limits, llm, tts, voice
from app.server import app

QUESTION = {"session_id": "s", "question": "How many grants did Ahmed Al Mansoori (P001) get till now?",
            "model": "ignored", "llm": "local", "thinking": "high"}
SPEC = {"mode": "aggregate", "reason": None, "person": {"reference": "P001"}, "people": [], "metrics": ["paid_count"],
        "period": {"mode": "preset", "preset": "all_time"}}


def forbidden(*a, **k):
    raise AssertionError("hosted mode must not touch a local AI service")


@pytest.fixture
def hosted(db, monkeypatch):
    for name, value in {"HOSTED": "1", "OPENAI_API_KEY": "test-openai", "GOOGLE_STT_API_KEY": "test-google",
                        "GOOGLE_TTS_API_KEY": "", "OPENAI_MODEL": "", "DAILY_PAID_CALL_CAP": "",
                        "RATE_LIMIT_PER_MINUTE": "", "ACCESS_CODE": "", "DATABASE_URL": ""}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("app.settings._cache", {})
    for target, name in ((llm, "loaded_models"), (llm, "client"), (llm, "cloud_available"), (llm, "complete_json"),
                         (llm, "complete_json_cloud"), (tts, "local_ready"), (tts, "_kokoro"), (tts, "_say_arabic"),
                         (voice, "_transcribe"), (voice, "_transcribe_limited"), (voice, "warm_up")):
        monkeypatch.setattr(target, name, forbidden)
    limits.reset()
    agent.SESSIONS.clear()
    sent = []

    def handler(request):
        sent.append(request)
        if request.url.host == "api.openai.com":
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(SPEC)}}], "usage": {}})
        if request.url.host == "texttospeech.googleapis.com":
            return httpx.Response(200, json={"audioContent": base64.b64encode(b"mp3").decode()})
        return httpx.Response(200, json={"results": [{"alternatives": [{"transcript": "hello"}]}]})

    fake = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(llm, "_openai_http", fake)
    monkeypatch.setattr(voice, "_http", fake)
    monkeypatch.setattr(tts, "_http", fake)
    client = TestClient(app)
    client.sent = sent
    yield client
    limits.reset()


def tone():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i / 6))) for i in range(16000)))
    return buf.getvalue()


def has_ffmpeg():
    try:
        return subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


def speak(client):
    return client.post("/api/voice", files={"audio": ("q.wav", tone(), "audio/wav")},
                       data={"audio_mode": "local", "lang": "en", "stt_provider": "openai"})


def test_ask_uses_openai_with_a_strict_schema_whatever_the_visitor_chose(hosted):
    r = hosted.post("/api/ask", json=QUESTION).json()
    assert r["status"] == "answer" and r["llm"] == "cloud" and r["model"] == "gpt-6-luna" and r["steps"]["rows"] == [[9]]
    (request,) = hosted.sent
    body = json.loads(request.content)
    assert body["model"] == "gpt-6-luna" and body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"]["additionalProperties"] is False


def test_model_name_comes_from_the_environment(hosted, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "other-model")
    assert hosted.post("/api/ask", json=QUESTION).json()["model"] == "other-model"


def test_health_and_model_probe_nothing_local(hosted):
    health = hosted.get("/api/health").json()
    assert health["hosted"] and health["ok"] and health["tts"] == {"cloud": True}
    assert hosted.get("/api/model").json()["loaded"] == []
    assert hosted.sent == []


@pytest.mark.parametrize("path", ["/api/bench", "/api/reports", "/api/questions"])
def test_developer_tools_are_blocked(hosted, path):
    r = hosted.post(path, json={}) if path == "/api/bench" else hosted.get(path)
    assert r.status_code == 403


def test_daily_cap_stops_paid_calls_with_a_plain_message(hosted, monkeypatch):
    monkeypatch.setenv("DAILY_PAID_CALL_CAP", "2")
    assert hosted.post("/api/ask", json=QUESTION).status_code == 200
    assert hosted.post("/api/tts", json={"text": "hi", "lang": "en"}).status_code == 200
    r = hosted.post("/api/ask", json=QUESTION)
    assert r.status_code == 429 and r.json()["message"] == limits.DAILY_MESSAGE
    assert hosted.post("/api/tts", json={"text": "hi", "lang": "en"}).status_code == 204   # silent, not paid
    assert len(hosted.sent) == 2


def test_rate_limit_is_per_visitor(hosted, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")
    one = {"cf-connecting-ip": "203.0.113.1"}
    for _ in range(2):
        assert hosted.post("/api/ask", json=QUESTION, headers=one).status_code == 200
    r = hosted.post("/api/ask", json=QUESTION, headers=one)
    assert r.status_code == 429 and r.json()["message"] == limits.RATE_MESSAGE
    assert hosted.post("/api/ask", json=QUESTION, headers={"cf-connecting-ip": "203.0.113.2"}).status_code == 200
    assert len(hosted.sent) == 3


def test_oversized_requests_are_refused_before_any_paid_call(hosted):
    big = hosted.post("/api/voice", files={"audio": ("q.wav", b"0" * (voice.HOSTED_MAX_BYTES + 8192), "audio/wav")})
    assert big.status_code == 413
    assert hosted.post("/api/tts", json={"text": "a" * 20000, "lang": "en"}).status_code == 413
    assert hosted.post("/api/ask", json={**QUESTION, "question": "a" * 600}).status_code == 413
    assert hosted.sent == []


@pytest.mark.skipif(not has_ffmpeg(), reason="needs ffmpeg")
def test_google_speech_to_text(hosted):
    r = speak(hosted).json()
    assert r["text"] == "hello" and r["engine"] == "google"


@pytest.mark.skipif(not has_ffmpeg(), reason="needs ffmpeg")
def test_google_failure_is_an_honest_error_with_no_local_fallback(hosted, monkeypatch):
    monkeypatch.setattr(voice, "_http", httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED"}}))))
    r = speak(hosted)
    assert r.status_code == 422 and r.json()["message"] == voice.HOSTED_UNAVAILABLE


def test_google_tts_failure_is_silent(hosted, monkeypatch):
    monkeypatch.setattr(tts, "_http", httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(403, json={}))))
    assert hosted.post("/api/tts", json={"text": "hi", "lang": "ar"}).status_code == 204


def test_openai_failure_does_not_leak_the_error_body(hosted, monkeypatch):
    monkeypatch.setattr(llm, "_openai_http", httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(401, json={"error": {"message": "Incorrect key sk-secret", "code": "x"}}))))
    r = hosted.post("/api/ask", json=QUESTION)
    assert r.json()["status"] == "error" and "sk-secret" not in r.text


def test_local_mode_has_no_limits(db, monkeypatch):
    monkeypatch.delenv("HOSTED", raising=False)
    monkeypatch.setattr("app.settings._cache", {})
    monkeypatch.setenv("DAILY_PAID_CALL_CAP", "0")
    limits.spend("openai")
    assert TestClient(app).get("/api/questions").status_code == 200


GATED = ["/", "/api/home", "/api/requests", "/api/people", "/api/model", "/api/bench/x", "/api/nope",
         "/files/tiles/g01_r1c1.jpg", "/assets/x.js", "/demo/staff.webp", "/favicon.ico", "/docs"]


@pytest.fixture
def gated(hosted, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "open-sesame")
    return TestClient(app, base_url="https://demo.example", follow_redirects=False)


@pytest.mark.parametrize("path", GATED)
def test_without_the_code_everything_is_401(gated, path):
    r = gated.get(path)
    assert r.status_code == 401 and "This is a private demo" in r.text and "noindex" in r.headers["x-robots-tag"]


def test_without_the_code_no_paid_call_is_possible(gated, hosted):
    for path in ("/api/ask", "/api/tts", "/api/voice", "/api/choose", "/api/reset"):
        assert gated.post(path, json=QUESTION).status_code == 401
    assert hosted.sent == []


def test_health_and_robots_stay_open_and_reveal_nothing(gated):
    assert gated.get("/api/health").json() == {"ok": True}
    assert gated.get("/robots.txt").text == "User-agent: *\nDisallow: /\n"


def test_the_private_link_sets_a_secure_cookie_and_opens_the_app(gated):
    r = gated.get("/?k=open-sesame")
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie and "open-sesame" not in cookie
    assert gated.get("/api/home").status_code == 200 and gated.get("/").status_code == 200
    assert gated.get("/api/health").json()["hosted"] is True
    assert gated.post("/api/ask", json=QUESTION).json()["status"] == "answer"


def test_a_wrong_code_or_a_forged_cookie_stays_out(gated):
    assert gated.get("/?k=guess").status_code == 401
    assert gated.get("/api/home?k=open-sesame").status_code == 401          # only the front page takes the code
    gated.cookies.set("pa_demo", "open-sesame")
    assert gated.get("/api/home").status_code == 401


def test_code_guessing_is_rate_limited(gated, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    codes = [gated.get(f"/?k=guess{i}").status_code for i in range(5)]
    assert codes == [401, 401, 401, 429, 429]


def test_no_access_code_means_no_gate(hosted):
    assert hosted.get("/api/home").status_code == 200
    assert hosted.get("/robots.txt").text.endswith("Disallow: /\n")
