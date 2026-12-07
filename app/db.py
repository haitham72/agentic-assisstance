"""SQLite access. rw_engine() is for the loader only; the app uses ro_connect()/ro_engine()."""
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "assistance.db"
AS_OF = "2026-12-07 23:59:59"   # frozen Dubai-local as_of (stored in app_config by the loader)


def rw_engine(path=DB_PATH):
    """Read-write engine with foreign keys ON. Used only by scripts/load_data.py."""
    eng = create_engine(f"sqlite:///{path}")

    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return eng


def ro_connect(path=None):
    """Raw sqlite3 connection opened read-only, with query_only=ON as a second guard."""
    conn = sqlite3.connect(f"file:{Path(path or DB_PATH).resolve()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only=ON")
    return conn


_ENGINES = {}


def ro_engine(path=None):
    """SQLAlchemy engine whose connections all come from ro_connect() (cached per path)."""
    path = Path(path or DB_PATH).resolve()
    if path not in _ENGINES:
        _ENGINES[path] = create_engine("sqlite://", creator=lambda: ro_connect(path), poolclass=NullPool)
    return _ENGINES[path]
