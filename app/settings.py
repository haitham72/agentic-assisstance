"""Settings loader: process environment first, then this repo's .env (never printed or logged)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_cache = None


def _dotenv():
    global _cache
    if _cache is None:
        _cache = {}
        p = ROOT / ".env"
        if p.is_file():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    _cache[k.strip()] = v.strip().replace("\r", "").strip('"').strip("'")
    return _cache


def get(name, default=None):
    return (os.environ.get(name) or _dotenv().get(name) or default or "").replace("\r", "") or default


def has(name):
    return bool(get(name))
