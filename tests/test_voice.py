import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from app import agent, llm, voice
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
    assert set(j) == {"text", "lang", "ms"} and j["text"] == "كم منحة استلم أحمد؟" and j["lang"] == "ar"
    assert fake_stt == [".wav"]               # always decoded to 16 kHz wav first


def test_voice_language_is_en_or_ar(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "_to_wav", lambda src, dst: None)
    monkeypatch.setattr(voice, "_transcribe", lambda p: {"text": "hello there", "language": "fr"})
    assert voice.transcribe_bytes(b"x", ".wav")["lang"] == "en"
    monkeypatch.setattr(voice, "_transcribe", lambda p: {"text": "مرحبا", "language": "fa"})
    assert voice.transcribe_bytes(b"x", ".wav")["lang"] == "ar"


def test_voice_errors(monkeypatch):
    c = TestClient(app)
    assert c.post("/api/voice", files={"audio": ("a.wav", b"", "audio/wav")}).status_code == 422
    assert c.post("/api/voice").status_code == 422
    if shutil.which("ffmpeg"):
        assert c.post("/api/voice", files={"audio": ("a.wav", b"not audio", "audio/wav")}).status_code == 422


def test_cloud_provider_uses_codex_path(db, monkeypatch):
    calls = []

    def fake_cloud(messages, schema, thinking, model=None, **kw):
        calls.append(model)
        import json
        return {"content": json.dumps({"person": None, "metrics": ["paid_count"],
                                       "period": {"mode": "preset", "preset": "all_time"}}),
                "model": llm.CLOUD_MODEL_NAME, "ms": 7, "thinking_effective": None}
    monkeypatch.setattr(llm, "complete_json_cloud", fake_cloud)
    r = TestClient(app).post("/api/ask", json={"session_id": "c", "question": "q", "provider": "cloud"}).json()
    assert r["status"] == "answer" and r["model"] == "codex-cli" and r["steps"]["rows"][0][0] > 0


def test_cloud_unavailable_is_an_honest_llm_error(db, monkeypatch):
    def boom(*a, **k):
        raise llm.LLMError("llm_error", "codex CLI not found")
    monkeypatch.setattr(llm, "complete_json_cloud", boom)
    r = TestClient(app).post("/api/ask", json={"session_id": "c", "question": "q", "provider": "cloud"}).json()
    assert r["status"] == "error" and r["error"]["stage"] == "llm"


def test_strict_schema_for_codex():
    from app.schema import QuerySpec
    s = llm.strict_schema(QuerySpec.model_json_schema())
    assert "oneOf" not in str(s) and "const" not in str(s) and "default" not in str(s)
    for node in (s, *s["$defs"].values()):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
