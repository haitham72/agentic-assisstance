import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm, settings, tts, voice
from app.server import WARM, app


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "test-key-not-real")


def fake_http(monkeypatch, handler):
    monkeypatch.setattr(tts, "_http", httpx.Client(transport=httpx.MockTransport(handler)))


def no_keys(monkeypatch):
    for k in ("GOOGLE_TTS_API_KEY", "GOOGLE_STT_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(settings, "_cache", {})


def test_cloud_tts_204_without_key(monkeypatch):
    no_keys(monkeypatch)
    r = TestClient(app).post("/api/tts", json={"text": "hello", "lang": "en", "audio_mode": "cloud"})
    assert r.status_code == 204 and r.content == b""


def test_cloud_tts_google_request_shape(monkeypatch, key):
    seen = {}

    def handler(request):
        seen["url"], seen["key"], seen["body"] = str(request.url), request.headers["x-goog-api-key"], json.loads(request.content)
        return httpx.Response(200, json={"audioContent": base64.b64encode(b"ID3fake-mp3").decode()})
    fake_http(monkeypatch, handler)
    monkeypatch.setenv("GOOGLE_TTS_VOICE_AR", "ar-XA-Standard-A")
    r = TestClient(app).post("/api/tts", json={"text": "مرحبا", "lang": "ar", "audio_mode": "cloud"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3fake-mp3"
    assert seen["url"] == "https://texttospeech.googleapis.com/v1/text:synthesize" and seen["key"] == "test-key-not-real"
    assert seen["body"]["voice"] == {"languageCode": "ar-XA", "name": "ar-XA-Standard-A"}
    monkeypatch.delenv("GOOGLE_TTS_VOICE_EN", raising=False)
    TestClient(app).post("/api/tts", json={"text": "hi", "lang": "en", "audio_mode": "cloud"})
    assert seen["body"]["voice"] == {"languageCode": "en-US", "name": "en-US-Standard-F"}
    assert seen["body"]["audioConfig"] == {"audioEncoding": "MP3"}


@pytest.mark.parametrize("failure", ["http500", "timeout", "garbage"])
def test_any_cloud_error_is_204(monkeypatch, key, failure):
    def handler(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("slow")
        if failure == "http500":
            return httpx.Response(500, json={"error": "x"})
        return httpx.Response(200, json={"nope": 1})
    fake_http(monkeypatch, handler)
    assert TestClient(app).post("/api/tts", json={"text": "hi", "lang": "en", "audio_mode": "cloud"}).status_code == 204


def test_local_tts_english_kokoro_and_arabic_say(monkeypatch):
    seen = {}

    def kokoro(request):
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, content=b"ID3kokoro")
    fake_http(monkeypatch, kokoro)
    r = TestClient(app).post("/api/tts", json={"text": "Hello there", "lang": "en"})
    assert r.status_code == 200 and r.content == b"ID3kokoro" and seen["url"] == "http://127.0.0.1:8031/v1/audio/speech"
    assert seen["body"]["input"] == "Hello there" and seen["body"]["response_format"] == "mp3"
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd[0])
        if cmd[0] == "ffmpeg":
            open(cmd[-1], "wb").write(b"ID3say-mp3")
        return type("R", (), {"returncode": 0})()
    monkeypatch.setattr(tts, "_run", fake_run)
    r = TestClient(app).post("/api/tts", json={"text": "مرحبا", "lang": "ar", "audio_mode": "local"})
    assert r.status_code == 200 and r.content == b"ID3say-mp3" and calls == ["say", "ffmpeg"]
    fake_http(monkeypatch, lambda req: httpx.Response(500))
    assert TestClient(app).post("/api/tts", json={"text": "Hello", "lang": "en"}).status_code == 204     # Kokoro down


def test_tts_key_never_in_responses(monkeypatch, key):
    fake_http(monkeypatch, lambda req: httpx.Response(403, text="bad key test-key-not-real"))
    r = TestClient(app).post("/api/tts", json={"text": "hi", "lang": "en", "audio_mode": "cloud"})
    assert r.status_code == 204 and "test-key-not-real" not in r.text and tts.TTS_TIMEOUT == 2.0
    assert TestClient(app).post("/api/tts", json={"text": " ", "lang": "en"}).status_code == 204
    assert TestClient(app).post("/api/tts", json={"text": "hi", "lang": "fr"}).status_code == 204


def test_settings_strip_carriage_returns(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ROOT", tmp_path)
    (tmp_path / ".env").write_bytes(b"GOOGLE_TTS_VOICE_EN=en-US-Standard-F\r\nOTHER=1\r\n")
    monkeypatch.setattr(settings, "_cache", None)
    monkeypatch.delenv("GOOGLE_TTS_VOICE_EN", raising=False)
    assert settings.get("GOOGLE_TTS_VOICE_EN") == "en-US-Standard-F"


def test_health_shape(monkeypatch):
    monkeypatch.setattr(llm, "loaded_models", lambda: (["a", "b"], True))
    monkeypatch.setattr(llm, "cloud_available", lambda: True)
    monkeypatch.setattr(voice, "_ready", True)
    monkeypatch.setattr(tts, "local_ready", lambda: True)
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "x")
    monkeypatch.delenv("GOOGLE_STT_API_KEY", raising=False)
    monkeypatch.setattr(settings, "_cache", {})
    WARM.clear(); WARM.update({"models": {"a": 0.5, "b": 0.7}, "done": True, "loaded": ["a", "b"]})
    j = TestClient(app).get("/api/health").json()
    assert j == {"ok": True, "llm_local_loaded": ["a", "b"], "llm_cloud": {"model": "codex-cli", "ok": True},
                 "stt": {"local": True, "cloud": False}, "tts": {"local": True, "cloud": True}, "warm": True}
    WARM["models"]["b"] = None
    assert TestClient(app).get("/api/health").json()["warm"] is False
    WARM.clear(); WARM.update({"models": {}, "done": False})
    monkeypatch.setattr(llm, "loaded_models", lambda: ([], False))
    monkeypatch.setattr(llm, "cloud_available", lambda: False)
    j = TestClient(app).get("/api/health").json()
    assert j["ok"] is False and j["llm_local_loaded"] == [] and j["warm"] is False


def test_warm_everything_calls_each_loaded_model_once(monkeypatch):
    from app import server
    calls = []
    monkeypatch.setattr(voice, "warm_up", lambda: None)
    monkeypatch.setattr(llm, "loaded_models", lambda: (["a", "b"], True))
    monkeypatch.setattr(llm, "complete_json", lambda m, s, t, model, timeout=None: calls.append(model) or {})
    WARM.clear(); WARM.update({"models": {}, "done": False})
    server._warm_everything()
    assert calls == ["a", "b"] and WARM["done"] and set(WARM["models"]) == {"a", "b"}
