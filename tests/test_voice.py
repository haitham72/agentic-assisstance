import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from conftest import canned

from app import agent, llm, settings, voice
from app.server import app

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def tone(tmp_path, ext):
    out = tmp_path / f"t{ext}"
    codec = {".wav": [], ".m4a": ["-c:a", "aac"], ".webm": ["-c:a", "libopus"]}[ext]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    *codec, str(out)], check=True)
    return out.read_bytes()


@pytest.fixture
def fake_stt(monkeypatch):
    seen = []

    def fake(path):
        import os
        seen.append(os.path.splitext(path)[1])
        return {"text": " كم منحة استلم أحمد؟ ", "language": "ar"}
    monkeypatch.setattr(voice, "_transcribe", fake)
    return seen


@needs_ffmpeg
@pytest.mark.parametrize("ext", [".wav", ".m4a", ".webm"])
def test_voice_accepts_webm_m4a_wav(tmp_path, fake_stt, ext):
    r = TestClient(app).post("/api/voice", files={"audio": (f"clip{ext}", tone(tmp_path, ext), "audio/x")})
    assert r.status_code == 200
    j = r.json()
    assert set(j) == {"text", "lang", "ms", "engine"} and j["engine"] == "whisper" and j["text"] == "كم منحة استلم أحمد؟" and j["lang"] == "ar"
    assert fake_stt == [".wav"]               # always decoded to 16 kHz wav first


def test_voice_language_is_en_or_ar(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "_to_wav", lambda src, dst: None)
    monkeypatch.setattr(voice, "_transcribe", lambda p: {"text": "hello there", "language": "fr"})
    assert voice.transcribe_bytes(b"x", ".wav")["lang"] == "en"
    monkeypatch.setattr(voice, "_transcribe", lambda p: {"text": "مرحبا", "language": "fa"})
    assert voice.transcribe_bytes(b"x", ".wav")["lang"] == "ar"


def test_voice_errors(monkeypatch):
    c = TestClient(app)
    r = c.post("/api/voice", files={"audio": ("a.wav", b"", "audio/wav")})
    assert r.status_code == 422 and r.json()["status"] == "error" and r.json()["stage"] == "stt"
    assert c.post("/api/voice").status_code == 422
    if shutil.which("ffmpeg"):
        assert c.post("/api/voice", files={"audio": ("a.wav", b"not audio", "audio/wav")}).status_code == 422


def codex(content, calls=None):
    def complete(messages, schema, thinking, model=None, **kw):
        if calls is not None:
            calls.append(model)
        if isinstance(content, Exception):
            raise content
        return {"content": json.dumps(content), "model": llm.CLOUD_MODEL_NAME, "ms": 7, "thinking_effective": None, "reasoning_tokens": 0}
    return complete


def test_cloud_llm_answers_via_codex_cli(db):
    from conftest import canned
    spec = {"person": None, "metrics": ["paid_count"], "period": {"mode": "preset", "preset": "all_time"}}
    calls = []
    r = agent.ask("c", "q", "high", "qwen3.5-4b", complete=codex(spec, calls), llm_choice="cloud")
    assert r.status == "answer" and r.llm == "cloud" and r.fallback is None and r.model == "codex-cli"
    assert calls == ["codex-cli"] and r.thinking_budget == 0          # thinking applies to local only


def test_cloud_failure_or_timeout_falls_back_once_to_local(db):
    spec = {"person": None, "metrics": ["paid_count"], "period": {"mode": "preset", "preset": "all_time"}}
    for exc in (llm.LLMError("timeout", "timeout after 12s"), llm.LLMError("llm_error", "codex exec failed")):
        calls = []
        local = canned(json.dumps(spec))
        orig = llm.complete_json
        llm.complete_json = local
        try:
            r = agent.ask("c", "q", "instant", "qwen3.5-4b", complete=codex(exc, calls), llm_choice="cloud")
        finally:
            llm.complete_json = orig
        assert r.status == "answer" and r.fallback == "local" and r.llm == "local" and r.model == "fake-model"
        assert calls == ["codex-cli"] and len(local.calls) == 1        # exactly one retry on local


def test_cloud_without_a_local_model_returns_the_cloud_error(db, monkeypatch):
    monkeypatch.delenv("FALLBACK_LOCAL_MODEL", raising=False)
    monkeypatch.setattr(settings, "_cache", {})
    r = agent.ask("c", "q", "instant", None, complete=codex(llm.LLMError("llm_error", "boom")), llm_choice="cloud")
    assert r.status == "error" and r.error["stage"] == "llm" and r.fallback is None


def test_ask_endpoint_llm_switch(db, monkeypatch):
    c = TestClient(app)
    assert c.post("/api/ask", json={"session_id": "c", "question": "q", "llm": "gpt"}).status_code == 422
    monkeypatch.setattr(llm, "complete_json_cloud", codex({"person": None, "metrics": ["paid_count"],
                                                           "period": {"mode": "preset", "preset": "all_time"}}))
    r = c.post("/api/ask", json={"session_id": "c", "question": "q", "llm": "cloud"}).json()
    assert r["status"] == "answer" and r["llm"] == "cloud" and r["model"] == "codex-cli"
    def down(*a, **k):                     # LM Studio not reachable (independent of the dev machine)
        raise llm.LLMError("llm_error", "connection refused")
    monkeypatch.setattr(llm, "complete_json", down)
    r = c.post("/api/ask", json={"session_id": "c", "question": "q", "model": "m"}).json()       # default local, no LM Studio
    assert r["llm"] == "local" and r["status"] == "error"


def test_strict_schema_for_codex():
    from app.schema import QuerySpec
    s = llm.strict_schema(QuerySpec.model_json_schema())
    text = json.dumps(s)
    assert '"oneOf"' not in text and '"const"' not in text and '"default"' not in text
    for node in (s, *s["$defs"].values()):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
    assert llm.CLOUD_TIMEOUT_S == 12.0


def test_stt_hard_time_limit(monkeypatch):
    import time
    monkeypatch.setattr(voice, "_transcribe", lambda p: time.sleep(2) or {"text": "x", "language": "en"})
    monkeypatch.setattr(voice, "_to_wav", lambda s, d: None)
    monkeypatch.setattr(voice, "STT_LIMIT_S", 0.2)
    t = time.perf_counter()
    r = TestClient(app).post("/api/voice", files={"audio": ("a.wav", b"x", "audio/wav")})
    assert time.perf_counter() - t < 1.5
    assert r.status_code == 504 and r.json()["stage"] == "stt" and "longer than" in r.json()["message"]


def test_llm_time_limits_scale_with_budget():
    assert llm.time_limit(0) == 8.0 and llm.time_limit(200) == 20.0 and llm.time_limit(500) == 38.0
    assert llm.time_limit("adaptive") == 8.0


def test_llm_timeout_is_a_clean_error(db):
    import httpx
    def slow(request):
        raise httpx.ReadTimeout("slow")
    llm._client = httpx.Client(base_url="http://x", transport=httpx.MockTransport(slow))
    try:
        r = agent.ask("s", "q", "instant", "m")
    finally:
        llm._client = None
    assert r.status == "error" and r.error["stage"] == "llm" and r.error["message"].startswith("timeout")


@pytest.mark.parametrize(("requested", "primary", "expected_lang"), [
    ("auto", "en-US", "ar"), ("en", "en-US", "en"), ("ar", "ar-AE", "ar"),
])
def test_google_stt_with_phrase_hints_and_fallback(monkeypatch, db, requested, primary, expected_lang):
    import httpx
    from app import settings
    monkeypatch.setattr(voice, "_to_wav", lambda s, d: None)
    monkeypatch.setattr(voice.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0, "stderr": ""})())
    monkeypatch.setattr(voice, "_transcribe", lambda p, language=None: seen.setdefault("whisper_lang", language) and None or {"text": "whisper text", "language": "en"})
    monkeypatch.setenv("GOOGLE_STT_API_KEY", "test-key-not-real")
    monkeypatch.setattr(settings, "_cache", {})
    monkeypatch.setattr(voice, "_phrases", None)
    seen = {}

    def handler(request):
        seen["key"], seen["body"], seen["url"] = request.headers["x-goog-api-key"], json.loads(request.content), str(request.url)
        result = {"alternatives": [{"transcript": "كم منحة" if expected_lang == "ar" else "how many grants"}]}
        if requested == "auto":
            result["languageCode"] = "ar-ae"
        return httpx.Response(200, json={"results": [result]})
    monkeypatch.setattr(voice, "_http", httpx.Client(transport=httpx.MockTransport(handler)))
    orig = voice._google_transcribe

    def google(src, *, lang):
        open(src + ".flac", "wb").write(b"flac")          # ffmpeg is stubbed: write the FLAC the function reads
        return orig(src, lang=lang)
    monkeypatch.setattr(voice, "_google_transcribe", google)
    j = voice.transcribe_bytes(b"x", ".wav", "cloud", lang=requested)
    assert j["engine"] == "google" and j["lang"] == expected_lang
    assert j["text"] == ("كم منحة" if expected_lang == "ar" else "how many grants")
    cfg = seen["body"]["config"]
    assert seen["url"] == "https://speech.googleapis.com/v1/speech:recognize" and seen["key"] == "test-key-not-real"
    assert cfg["encoding"] == "FLAC" and cfg["sampleRateHertz"] == 16000
    assert cfg["languageCode"] == primary
    if requested == "auto":
        assert cfg["alternativeLanguageCodes"] == ["ar-AE"]
    else:
        assert "alternativeLanguageCodes" not in cfg
    phrases = cfg["speechContexts"][0]["phrases"]
    assert {"Ahmed Al Mansoori", "grants"}.issubset(phrases) == (requested != "ar")
    assert {"أحمد المنصوري", "منحة"}.issubset(phrases) == (requested != "en")
    if requested == "en":
        assert all(not voice._ARABIC.search(phrase) for phrase in phrases)
    if requested == "ar":
        assert all(not voice._LATIN.search(phrase) for phrase in phrases)
    if requested == "auto":
        assert len(phrases) >= 80
    monkeypatch.setattr(voice, "_http", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    j = voice.transcribe_bytes(b"x", ".wav", "cloud", lang=requested)
    assert j["engine"] == "whisper" and j["text"] == "whisper text"          # any Google error -> local whisper
    assert voice.transcribe_bytes(b"x", ".wav")["engine"] == "whisper"        # default mode is local


@pytest.mark.parametrize("detected", ["ar", "en"])
def test_whisper_locks_detected_language_with_matching_hints(monkeypatch, detected):
    import sys, types
    seen = {}
    fake = types.SimpleNamespace(transcribe=lambda path, **kw: seen.update(kw) or {"text": "x", "language": "zh"})
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake)
    monkeypatch.setattr(voice, "_detect", lambda path, hint=None: detected)
    out = voice._transcribe("a.wav")
    assert seen["language"] == detected and out["language"] == detected      # locked for the whole clip
    assert seen["temperature"] == 0.1 and seen["condition_on_previous_text"] is False
    assert ("منحة" in seen["initial_prompt"]) == (detected == "ar") and ("grants" in seen["initial_prompt"]) == (detected == "en")


def test_voice_endpoint_accepts_audio_mode_and_language(monkeypatch):
    seen = []

    def transcribe(data, suffix, mode, *, lang, provider):
        seen.append((mode, lang, provider))
        return {"text": "t", "lang": "en", "ms": 1, "engine": "whisper"}

    monkeypatch.setattr(voice, "transcribe_bytes", transcribe)
    client = TestClient(app)
    files = {"audio": ("a.wav", b"x", "audio/wav")}
    assert client.post("/api/voice", files=files).status_code == 200
    for lang in ("en", "ar", "auto"):
        assert client.post("/api/voice", files=files, data={"audio_mode": "cloud", "lang": lang}).status_code == 200
    assert client.post("/api/voice", files=files, data={"lang": "fr"}).status_code == 422
    assert client.post("/api/voice", files=files, data={"audio_mode": "cloud", "stt_provider": "openai"}).status_code == 200
    assert client.post("/api/voice", files=files, data={"stt_provider": "azure"}).status_code == 422
    assert seen == [("local", "auto", "google"), ("cloud", "en", "google"), ("cloud", "ar", "google"),
                    ("cloud", "auto", "google"), ("cloud", "auto", "openai")]


@pytest.mark.parametrize(("requested", "reply", "expected_lang"), [
    ("auto", "كم منحة", "ar"), ("en", "how many grants", "en"), ("ar", "كم منحة", "ar"),
])
def test_openai_stt_fake_transport_and_fallback(monkeypatch, requested, reply, expected_lang):
    import httpx
    monkeypatch.setattr(voice, "_to_wav", lambda s, d: open(d, "wb").write(b"\0" * 20000))   # fake speech-length WAV
    monkeypatch.setattr(voice, "_transcribe", lambda p, *a, **k: {"text": "whisper text", "language": "en"})
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(settings, "_cache", {})
    seen = {}

    def handler(request):
        seen["auth"], seen["url"], seen["body"] = request.headers["authorization"], str(request.url), request.content
        return httpx.Response(200, json={"text": reply})
    monkeypatch.setattr(voice, "_http", httpx.Client(transport=httpx.MockTransport(handler)))
    j = voice.transcribe_bytes(b"x", ".wav", "cloud", lang=requested, provider="openai")
    assert j["engine"] == "openai" and j["lang"] == expected_lang and j["text"] == reply
    assert seen["url"] == voice.OPENAI_STT_URL and seen["auth"] == "Bearer test-key-not-real"
    body = seen["body"].decode("utf-8", "ignore")
    assert ('name="language"' in body) == (requested != "auto")
    assert "test-key-not-real" not in json.dumps(j)                          # the key never leaks into a response
    monkeypatch.setattr(voice, "_http", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429))))
    j = voice.transcribe_bytes(b"x", ".wav", "cloud", lang=requested, provider="openai")
    assert j["engine"] == "whisper" and j["text"] == "whisper text"          # no credits / any error -> local whisper
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.setattr(settings, "_cache", {})
    monkeypatch.setattr(settings, "ENV_FILES", ())
    assert voice.transcribe_bytes(b"x", ".wav", "cloud", provider="openai")["engine"] == "whisper"   # no key -> whisper


def test_collapse_whisper_repetition_loops():
    assert voice._collapse_repeats("how much did Ahmed get " + "thank you " * 20) == "how much did Ahmed get thank you"
    assert voice._collapse_repeats("منحة " * 30 + "كم استلم") == "منحة كم استلم"
    assert voice._collapse_repeats("very very good") == "very very good"            # 2x is normal speech


def test_silence_only_recording_returns_no_text(tmp_path):
    import shutil, subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    src = tmp_path / "silence.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "3", str(src)], check=True)
    r = voice.transcribe_bytes(src.read_bytes(), ".wav")
    assert r["text"] == "" and r["engine"] == "whisper"


def test_short_word_repeats_are_speech_not_loops():
    assert voice._collapse_repeats("very very very good") == "very very very good"
    assert voice._collapse_repeats("no no no") == "no no no"
    assert voice._collapse_repeats("show " * 6 + "grants") == "show grants"


def test_stt_prompt_has_first_names_in_the_clip_script(db):
    voice._first_names = None
    en, ar = voice.stt_prompt("en"), voice.stt_prompt("ar")
    assert "Rashid" in en and "grants" in en and not voice._ARABIC.search(en)
    assert "راشد" in ar and "منحة" in ar and not voice._LATIN.search(ar)
    assert "Rashid" in voice.stt_prompt("auto") and "راشد" in voice.stt_prompt("auto")
