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
    pass


def _to_wav(src, dst):
    """Any browser format -> 16 kHz mono wav (ffmpeg)."""
    try:
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-ac", "1", "-ar", "16000", dst],
                           capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise VoiceError("ffmpeg is not installed")
    if r.returncode != 0:
        raise VoiceError(f"could not decode audio: {r.stderr[-200:]}")


def _transcribe(path):
    import mlx_whisper
    with _lock:                       # one transcription at a time on the GPU
        return mlx_whisper.transcribe(path, path_or_hf_repo=STT_MODEL)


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


def transcribe_bytes(data: bytes, suffix: str):
    """Return {"text", "lang", "ms"}; lang is "en" or "ar"."""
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
        result = _transcribe(wav)
    text = result["text"].strip()
    lang = result.get("language", "en")
    if lang not in ("en", "ar"):      # the app speaks English and Arabic only
        lang = "ar" if re.search(r"[؀-ۿ]", text) else "en"
    return {"text": text, "lang": lang, "ms": round((time.perf_counter() - t) * 1000)}
