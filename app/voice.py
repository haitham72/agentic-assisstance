"""Local speech-to-text with mlx-whisper (Apple Silicon). The model is loaded once.

Measured here (5 s of synthetic speech, warm): whisper-small ~0.27 s, large-v3-turbo ~0.72 s for
both English and Arabic; the first call pays the model load (14-27 s), so warm_up() runs at start.
"""
import os
import re
import subprocess
import tempfile
import threading
import time

STT_MODEL = os.environ.get("STT_MODEL", "mlx-community/whisper-large-v3-turbo")
ALLOWED_SUFFIXES = {".webm", ".m4a", ".wav", ".mp3", ".mp4", ".ogg", ".aac"}
MAX_BYTES = 25 * 1024 * 1024
_lock = threading.Lock()
_ready = False


class VoiceError(Exception):
    def __init__(self, message, timeout=False):
        super().__init__(message)
        self.timeout = timeout


def _to_wav(src, dst):
    """Any browser format -> 16 kHz mono wav (ffmpeg)."""
    try:
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-ac", "1", "-ar", "16000", dst],
                           capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise VoiceError("ffmpeg is not installed")
    if r.returncode != 0:
        raise VoiceError(f"could not decode audio: {r.stderr[-200:]}")


STT_LIMIT_S = 5.0


def _transcribe(path):
    import mlx_whisper
    with _lock:                       # one transcription at a time on the GPU
        return mlx_whisper.transcribe(path, path_or_hf_repo=STT_MODEL, initial_prompt=" ".join(DOMAIN_WORDS))


def _transcribe_limited(path, limit=None):
    """Run the transcription with a hard time limit (default 5 s); never hangs the request."""
    import concurrent.futures
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    fut = ex.submit(_transcribe, path)
    try:
        return fut.result(timeout=limit or STT_LIMIT_S)
    except concurrent.futures.TimeoutError:
        raise VoiceError(f"speech-to-text took longer than {limit or STT_LIMIT_S:g} s", timeout=True)
    finally:
        ex.shutdown(wait=False)


def is_ready():
    return _ready


def warm_up():
    """Load the model once (silence is enough); safe to call from a background thread."""
    global _ready
    if _ready:
        return
    with tempfile.TemporaryDirectory() as d:
        wav = os.path.join(d, "silence.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
                        "-t", "1", wav], check=True, capture_output=True)
        _transcribe(wav)
    _ready = True


GOOGLE_STT_URL = "https://speech.googleapis.com/v1/speech:recognize"
GOOGLE_STT_LIMIT_S = 5.0
DOMAIN_WORDS = ["منحة", "منح", "مساعدة", "مساعدات", "دراهم", "درهم", "طبية", "نقدية", "grants", "dirhams", "medical", "office"]
_http = None   # tests inject an httpx.Client with a fake transport
_phrases = None
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_LATIN = re.compile(r"[A-Za-z]")


def _phrase_hints(lang):
    """Beneficiary names and domain words, limited to the selected script when requested."""
    global _phrases
    if _phrases is None:
        names = []
        try:
            from sqlalchemy import select
            from app.db import ro_engine
            from app.screens import PEOPLE
            with ro_engine().connect() as c:
                for en, ar in c.execute(select(PEOPLE.c.name_en, PEOPLE.c.name_ar)):
                    names += [en, ar]
        except Exception:
            names = []
        _phrases = list(dict.fromkeys(phrase for phrase in names + DOMAIN_WORDS if phrase))
    if lang == "en":
        return [phrase for phrase in _phrases if _LATIN.search(phrase) and not _ARABIC.search(phrase)]
    if lang == "ar":
        return [phrase for phrase in _phrases if _ARABIC.search(phrase) and not _LATIN.search(phrase)]
    return _phrases


def _google_transcribe(src_path, limit=GOOGLE_STT_LIMIT_S, *, lang="auto"):
    """Convert to FLAC and make one Google request using the selected language and phrase hints."""
    import base64
    import httpx
    from app import settings
    if not settings.has("GOOGLE_STT_API_KEY"):
        raise VoiceError("cloud STT is not configured")
    flac = src_path + ".flac"
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src_path, "-ac", "1", "-ar", "16000", flac],
                       capture_output=True, timeout=30)
    if r.returncode != 0:
        raise VoiceError("could not encode FLAC")
    with open(flac, "rb") as f:
        audio = base64.b64encode(f.read()).decode()
    language_code = "ar-AE" if lang == "ar" else "en-US"
    config = {"encoding": "FLAC", "sampleRateHertz": 16000, "languageCode": language_code,
              "enableAutomaticPunctuation": True, "speechContexts": [{"phrases": _phrase_hints(lang)}]}
    if lang == "auto":
        config["alternativeLanguageCodes"] = ["ar-AE"]
    body = {"config": config, "audio": {"content": audio}}
    resp = (_http or httpx.Client()).post(GOOGLE_STT_URL, json=body, timeout=limit,
                                         headers={"x-goog-api-key": settings.get("GOOGLE_STT_API_KEY")})
    resp.raise_for_status()
    results = resp.json().get("results") or []
    if not results:
        raise VoiceError("no speech recognised")
    detected = results[0].get("languageCode") or language_code
    return {"text": results[0]["alternatives"][0]["transcript"], "language": "ar" if detected.lower().startswith("ar") else "en"}


def cloud_stt_configured():
    from app import settings
    return settings.has("GOOGLE_STT_API_KEY")


def transcribe_bytes(data: bytes, suffix: str, audio_mode: str = "local", *, lang: str = "auto"):
    """Return {"text", "lang", "ms", "engine"}; lang is "en" or "ar". audio_mode "cloud" uses Google Speech-to-Text and falls
    back to local whisper on any error or a 5 s timeout."""
    suffix = suffix.lower() if suffix.lower() in ALLOWED_SUFFIXES else ".webm"
    if not data:
        raise VoiceError("empty audio")
    if len(data) > MAX_BYTES:
        raise VoiceError("audio too large")
    t = time.perf_counter()
    with tempfile.TemporaryDirectory() as d:
        src, wav = os.path.join(d, "in" + suffix), os.path.join(d, "stt16k.wav")
        with open(src, "wb") as f:
            f.write(data)
        _to_wav(src, wav)
        engine, result = "whisper", None
        if audio_mode == "cloud":
            try:
                result, engine = _google_transcribe(wav, lang=lang), "google"
            except Exception:
                result = None                       # fall back to local whisper below
        if result is None:
            result = _transcribe_limited(wav)
    text = result["text"].strip()
    lang = result.get("language", "en")
    if lang not in ("en", "ar"):      # the app speaks English and Arabic only
        lang = "ar" if re.search(r"[؀-ۿ]", text) else "en"
    return {"text": text, "lang": lang, "ms": round((time.perf_counter() - t) * 1000), "engine": engine}
