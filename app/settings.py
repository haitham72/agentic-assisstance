"""Settings loader: process environment first, then this repo's .env.hav, else .env (never printed or logged)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILES = (".env.hav", ".env")   # first one that exists is used
_cache = None


def _dotenv():
    global _cache
    if _cache is None:
        _cache = {}
        p = next((ROOT / n for n in ENV_FILES if (ROOT / n).is_file()), None)
        if p:
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    v = v.strip().replace("\r", "")
                    if v[:1] in "\"'" and v[:1] and v.count(v[0]) >= 2:      # quoted: keep everything inside
                        v = v[1:v.index(v[0], 1)]
                    else:                                                   # unquoted: drop an inline "  # comment"
                        v = v.split(" #", 1)[0].split("\t#", 1)[0].strip()
                    _cache[k.strip()] = v
    return _cache


def get(name, default=None):
    return (os.environ.get(name) or _dotenv().get(name) or default or "").replace("\r", "") or default


def has(name):
    return bool(get(name))


def hosted():
    """HOSTED=1: a public deployment. OpenAI for the model, Google for audio, nothing on this machine."""
    return str(get("HOSTED", "")).strip().lower() in ("1", "true", "yes")
