"""Public-link guard rails (hosted mode only): a daily cap on paid API calls and a per-visitor rate limit.
Counters live in memory: one server process, reset by a restart and at midnight Dubai time."""
import logging
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

from app import settings

log = logging.getLogger("uvicorn.error")
DUBAI = timezone(timedelta(hours=4))
DAILY_MESSAGE = "This demo has reached its limit for today. Please try again tomorrow."
RATE_MESSAGE = "Too many requests. Please wait a minute and try again."
_lock = threading.Lock()
_spent = {"day": None, "used": 0}
_hits: dict = {}            # visitor -> deque of request times


class LimitReached(Exception):
    pass


def _number(name, default):
    try:
        return int(settings.get(name, str(default)))
    except ValueError:
        return default


def spend(provider):
    """Count one paid call BEFORE it is made; raise when today's cap is used up."""
    if not settings.hosted():
        return
    cap = _number("DAILY_PAID_CALL_CAP", 300)
    with _lock:
        day = datetime.now(DUBAI).date()
        if _spent["day"] != day:
            _spent.update(day=day, used=0)
        if _spent["used"] >= cap:
            raise LimitReached(DAILY_MESSAGE)
        _spent["used"] += 1
        log.info("paid call %d/%d today: %s", _spent["used"], cap, provider)


def allow(visitor, now=None):
    """Sliding one-minute window per visitor."""
    now = time.monotonic() if now is None else now
    limit = _number("RATE_LIMIT_PER_MINUTE", 20)
    with _lock:
        if len(_hits) > 5000:                      # bounded memory on a public link
            _hits.clear()
        q = _hits.setdefault(visitor, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def reset():
    with _lock:
        _spent.update(day=None, used=0)
        _hits.clear()
