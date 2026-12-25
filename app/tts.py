"""Text-to-speech, two modes. Returns MP3 bytes, or None (the route answers 204) on any failure or after 2 s.

local: English = Kokoro only (our own container, /v1/audio/speech on 127.0.0.1:8031); no fallback, Kokoro down -> 204;
       Arabic  = macOS `say -v Majed` converted to mp3 by ffmpeg (Kokoro has no Arabic).
cloud: Google Cloud Text-to-Speech v1 (voices from GOOGLE_TTS_VOICE_EN / _AR); the key only through app.settings.
"""
import logging
import os
import subprocess
import tempfile
import time

import httpx

from app import limits, settings

log = logging.getLogger("uvicorn.error")
HOSTED_MAX_CHARS = 600

TTS_TIMEOUT = 2.0
KOKORO_URL = "http://127.0.0.1:8031/v1/audio/speech"
KOKORO_VOICE = "am_michael"          # male; women: af_heart, af_bella, bf_emma
ARABIC_VOICE = "Majed"
_http = None   # tests inject an httpx.Client with a fake transport
_run = subprocess.run


GOOGLE_TTS_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
GOOGLE_LANG = {"en": ("en-US", "en-US-Standard-D"), "ar": ("ar-XA", "ar-XA-Standard-B")}   # male, Standard tier (not WaveNet/Neural2)


def _google_key():
    # Hosted: one Google key may serve both speech-to-text and text-to-speech.
    return settings.get("GOOGLE_TTS_API_KEY") or (settings.get("GOOGLE_STT_API_KEY") if settings.hosted() else None)


def cloud_configured():
    return bool(_google_key())


def local_ready():
    """Kokoro answers on its port (the Arabic voice is macOS `say`, always there on this Mac)."""
    try:
        return _client().get(KOKORO_URL.rsplit("/v1/", 1)[0] + "/health", timeout=0.5).status_code == 200
    except Exception:
        return False


def _client():
    return _http or httpx.Client()


def _kokoro(text):
    r = _client().post(KOKORO_URL, json={"model": "kokoro", "input": text, "voice": settings.get("KOKORO_VOICE", KOKORO_VOICE),
                                         "response_format": "mp3"}, timeout=TTS_TIMEOUT)
    return r.content if r.status_code == 200 and r.content else None


def _say_arabic(text):
    with tempfile.TemporaryDirectory() as d:
        aiff, mp3 = os.path.join(d, "a.aiff"), os.path.join(d, "a.mp3")
        t = time.perf_counter()
        r = _run(["say", "-v", settings.get("ARABIC_SAY_VOICE", ARABIC_VOICE), "-o", aiff, text], capture_output=True, timeout=TTS_TIMEOUT)
        if r.returncode != 0:
            return None
        left = max(0.3, TTS_TIMEOUT - (time.perf_counter() - t))
        r = _run(["ffmpeg", "-y", "-loglevel", "error", "-i", aiff, "-codec:a", "libmp3lame", "-b:a", "64k", mp3],
                 capture_output=True, timeout=left)
        if r.returncode != 0 or not os.path.exists(mp3):
            return None
        return open(mp3, "rb").read()


def _google(text, lang):
    import base64
    code, default_voice = GOOGLE_LANG[lang]
    body = {"input": {"text": text}, "voice": {"languageCode": code, "name": settings.get(f"GOOGLE_TTS_VOICE_{lang.upper()}", default_voice)},
            "audioConfig": {"audioEncoding": "MP3"}}
    limits.spend("google-tts")
    r = _client().post(GOOGLE_TTS_URL, json=body, headers={"x-goog-api-key": _google_key()},
                       timeout=TTS_TIMEOUT)
    if r.status_code != 200:
        log.warning("Google text-to-speech failed: HTTP %s", r.status_code)
    return base64.b64decode(r.json()["audioContent"]) if r.status_code == 200 else None


def synthesize(text, lang, audio_mode="local"):
    if lang not in ("en", "ar") or not text or not text.strip():
        return None
    if settings.hosted():
        audio_mode = "cloud"
    text = text[:HOSTED_MAX_CHARS if settings.hosted() else 1500]
    try:
        if audio_mode == "cloud":
            return _google(text, lang) if cloud_configured() else None
        return _kokoro(text) if lang == "en" else _say_arabic(text)
    except Exception:           # any error, including a timeout, means silence (204)
        return None
