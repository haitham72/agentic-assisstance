"""Local speech-to-text with mlx-whisper (Apple Silicon). The model is loaded once.

Measured here (5 s of synthetic speech, warm): whisper-small ~0.27 s, large-v3-turbo ~0.72 s for
both English and Arabic; the first call pays the model load (14-27 s), so warm_up() runs at start.
"""
import logging
import os
import re
import subprocess
import tempfile
import threading
import time

from app import limits, settings  # noqa: E402

log = logging.getLogger("uvicorn.error")

# Env var, then .env.hav / .env. Alternatives: mlx-community/whisper-large-v3-mlx (full large-v3: better with
# accents and Arabic, ~2x slower), mlx-community/whisper-small-mlx (fast, weaker).
STT_MODEL = settings.get("STT_MODEL", "mlx-community/whisper-large-v3-turbo")
ALLOWED_SUFFIXES = {".webm", ".m4a", ".wav", ".mp3", ".mp4", ".ogg", ".aac"}
MAX_BYTES = 25 * 1024 * 1024
HOSTED_MAX_BYTES = 5 * 1024 * 1024
HOSTED_MAX_SECONDS = 60             # Google's limit for one synchronous request
HOSTED_UNAVAILABLE = "Speech-to-text is unavailable right now. Please type your question."
_lock = threading.Lock()
_ready = False


class VoiceError(Exception):
    def __init__(self, message, timeout=False):
        super().__init__(message)
        self.timeout = timeout


# Leading/trailing silence is what makes Whisper invent text (tap-to-stop records the pause before the tap).
# Trim both ends; pauses between words stay.
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15,areverse,"
        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.3,areverse")
MIN_SPEECH_BYTES = 16000 * 2 * 0.25        # < 0.25 s of audio left after trimming = no speech


def _to_wav(src, dst):
    """Any browser format -> 16 kHz mono wav (ffmpeg), silence trimmed at both ends."""
    try:
        cap = ["-t", str(HOSTED_MAX_SECONDS)] if settings.hosted() else []
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", TRIM, "-ac", "1", "-ar", "16000", *cap, dst],
                           capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise VoiceError("ffmpeg is not installed")
    if r.returncode != 0:
        raise VoiceError("could not decode audio" if settings.hosted() else f"could not decode audio: {r.stderr[-200:]}")


STT_LIMIT_S = 5.0


STT_TEMPERATURE = 0.1          # one fixed temperature: no fallback to 0.2..1.0 (high temperature = random scripts)
DETECT_SURE = 0.8              # below this, a short/accented clip's guess yields to the app's language


def _detect(path, hint=None):
    """Pick the clip's language ONCE, English or Arabic only. Whisper's own guess wins when it is sure;
    when it is not (e.g. a lone "hi"), the app's language (hint "en"/"ar") decides."""
    import mlx.core as mx
    from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
    from mlx_whisper.transcribe import ModelHolder
    model = ModelHolder.get_model(STT_MODEL, mx.float16)            # the same cached model transcribe() uses
    mel = log_mel_spectrogram(path, n_mels=model.dims.n_mels, padding=N_SAMPLES)
    _, probs = model.detect_language(pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16))
    en, ar = probs.get("en", 0.0), probs.get("ar", 0.0)
    best = "en" if en >= ar else "ar"
    if max(en, ar) >= DETECT_SURE or hint not in ("en", "ar"):
        return best
    return hint


_first_names = None


def first_names(lang):
    """Unique beneficiary FIRST names in one script (38 EN ~113 Whisper tokens, 37 AR ~148). Whisper reads only the
    last ~224 prompt tokens, so full names (424/486 tokens) would be cut; the lookup matches family names anyway."""
    global _first_names
    if _first_names is None:
        try:
            from app import people
            d = people.directory()
            _first_names = {"en": sorted({en.split()[0] for _, en, _ in d if en}),
                            "ar": sorted({ar.split()[0] for _, _, ar in d if ar})}
        except Exception:
            _first_names = {"en": [], "ar": []}
    return _first_names.get(lang, [])


def stt_prompt(lang):
    """Hint text for Whisper/OpenAI: domain words + beneficiary first names, same script as the clip
    ("auto" = both scripts) so a Gulf "Rashed" is written Rashed, not Roshan."""
    langs = ("en", "ar") if lang not in ("en", "ar") else (lang,)
    words = [w for w in DOMAIN_WORDS if lang not in ("en", "ar") or bool(_ARABIC.search(w)) == (lang == "ar")]
    names = [n for code in langs for n in first_names(code)]
    return ", ".join(words + names)


def _transcribe(path, hint=None):
    """Detect once, then LOCK that language for the whole clip (no en->ur->ar->zh drift inside a sentence)."""
    import mlx_whisper
    with _lock:                       # one transcription at a time on the GPU
        language = _detect(path, hint)
        out = mlx_whisper.transcribe(path, path_or_hf_repo=STT_MODEL, language=language, temperature=STT_TEMPERATURE,
                                     initial_prompt=stt_prompt(language),
                                     condition_on_previous_text=False)   # no feeding its own output back: no loops
    out["language"] = language
    return out


def _collapse_repeats(text, max_n=8):
    """A phrase of 2-8 words repeated 3+ times, or one word 5+ times, in a row (Whisper's loop) is kept once."""
    words = text.split()
    for n in range(1, max_n + 1):
        out, i = [], 0
        while i < len(words):
            chunk = words[i:i + n]
            reps = 1
            while words[i + reps * n:i + (reps + 1) * n] == chunk:
                reps += 1
            if reps >= (3 if n > 1 else 5) and len(chunk) == n:     # "no no no" / "very very very" is speech
                out += chunk
                i += reps * n
            else:
                out.append(words[i])
                i += 1
        words = out
    return " ".join(words)


def _transcribe_limited(path, limit=None, hint=None):
    """Run the transcription with a hard time limit (default 5 s); never hangs the request."""
    import concurrent.futures
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    fut = ex.submit(_transcribe, path, hint) if hint in ("en", "ar") else ex.submit(_transcribe, path)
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
    limits.spend("google-stt")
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


OPENAI_STT_URL = "https://api.openai.com/v1/audio/transcriptions"
OPENAI_STT_LIMIT_S = 5.0


def openai_stt_configured():
    from app import settings
    return settings.has("OPENAI_API_KEY")


def _openai_transcribe(wav_path, limit=OPENAI_STT_LIMIT_S, *, lang="auto"):
    """One OpenAI transcription request (speech-to-text ONLY; the LLM never uses OpenAI). lang "en"/"ar" locks the
    language (same-script hints); "auto" lets the model detect it. The language is read from the returned script."""
    import httpx
    from app import settings
    if not openai_stt_configured():
        raise VoiceError("OpenAI STT is not configured")
    with open(wav_path, "rb") as f:
        resp = (_http or httpx.Client()).post(
            OPENAI_STT_URL, timeout=limit, headers={"Authorization": f"Bearer {settings.get('OPENAI_API_KEY')}"},
            data={"model": settings.get("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe"), "response_format": "json",
                  "prompt": stt_prompt(lang),
                  **({"language": lang} if lang in ("en", "ar") else {})},
            files={"file": ("speech.wav", f, "audio/wav")})
    resp.raise_for_status()
    text = (resp.json().get("text") or "").strip()
    if not text:
        raise VoiceError("no speech recognised")
    return {"text": text, "language": "ar" if _ARABIC.search(text) else "en"}


def transcribe_bytes(data: bytes, suffix: str, audio_mode: str = "local", *, lang: str = "auto", provider: str = "google"):
    """Return {"text", "lang", "ms", "engine"}; lang is "en" or "ar". audio_mode "cloud" uses the chosen provider
    (provider "google" = Google Speech-to-Text, "openai" = OpenAI transcription) and falls back to local whisper
    on any error or a 5 s timeout."""
    suffix = suffix.lower() if suffix.lower() in ALLOWED_SUFFIXES else ".webm"
    if not data:
        raise VoiceError("empty audio")
    hosted = settings.hosted()
    if hosted:
        audio_mode, provider = "cloud", "google"      # nothing on this machine can transcribe
    if len(data) > (HOSTED_MAX_BYTES if hosted else MAX_BYTES):
        raise VoiceError("audio too large")
    t = time.perf_counter()
    with tempfile.TemporaryDirectory() as d:
        src, wav = os.path.join(d, "in" + suffix), os.path.join(d, "stt16k.wav")
        with open(src, "wb") as f:
            f.write(data)
        _to_wav(src, wav)
        if os.path.exists(wav) and os.path.getsize(wav) - 44 < MIN_SPEECH_BYTES:    # only silence was recorded
            return {"text": "", "lang": lang if lang in ("en", "ar") else "en",
                    "ms": round((time.perf_counter() - t) * 1000), "engine": "whisper"}
        engine, result = "whisper", None
        if audio_mode == "cloud":
            try:
                if provider == "openai":
                    result, engine = _openai_transcribe(wav, lang=lang), "openai"
                else:
                    result, engine = _google_transcribe(wav, lang=lang), "google"
            except limits.LimitReached:
                raise
            except VoiceError:
                if hosted:
                    raise
                result = None
            except Exception as e:
                if hosted:
                    status = getattr(getattr(e, "response", None), "status_code", None)
                    log.warning("Google speech-to-text failed: %s", f"HTTP {status}" if status else type(e).__name__)
                    raise VoiceError(HOSTED_UNAVAILABLE)
                result = None                       # fall back to local whisper below
        if result is None:
            result = _transcribe_limited(wav, hint=lang)        # the app language only breaks a tie
    text = _collapse_repeats(result["text"].strip())
    lang = result.get("language", "en")
    if lang not in ("en", "ar"):      # the app speaks English and Arabic only
        lang = "ar" if re.search(r"[؀-ۿ]", text) else "en"
    return {"text": text, "lang": lang, "ms": round((time.perf_counter() - t) * 1000), "engine": engine}
