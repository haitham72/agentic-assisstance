"""Database access. Local: SQLite. Hosted with DATABASE_URL: Postgres (Supabase session pooler), everything in one
dedicated schema. rw_engine()/pg_engine() without read_only are for the loader only; the app uses ro_engine()."""
import re
import sqlite3
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool

from app import settings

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
_FOREIGN_SCHEMAS = {"public", "auth", "storage", "realtime", "extensions", "graphql", "graphql_public", "vault",
                    "information_schema", "supabase_migrations", "supabase_functions"}


def postgres_url():
    """DATABASE_URL as a SQLAlchemy URL, in hosted mode only; None means SQLite."""
    url = settings.get("DATABASE_URL") if settings.hosted() else None
    return re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql+psycopg://", url) if url else None


def schema_name():
    """The one schema this app owns. Never a shared one: the loader drops and recreates its tables."""
    name = settings.get("DB_SCHEMA", "people_assistance")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", name) or name in _FOREIGN_SCHEMAS or name.startswith("pg_"):
        raise ValueError(f"DB_SCHEMA {name!r} is not allowed: use a schema that belongs only to this app")
    return name


def pg_engine(url, read_only=True):
    from psycopg.adapt import Loader

    class Number(Loader):      # Postgres returns sums and rounding as numeric; the app expects int / float
        def load(self, data):
            value = Decimal(bytes(data).decode())
            return float(value) if value.as_tuple().exponent != 0 else int(value)

    schema = schema_name()
    eng = create_engine(url, pool_size=2, max_overflow=3, pool_pre_ping=True, pool_recycle=300,
                        connect_args={"connect_timeout": 10})

    @event.listens_for(eng, "connect")
    def _session(dbapi_conn, _):
        dbapi_conn.adapters.register_loader("numeric", Number)
        dbapi_conn.execute(f'SET search_path TO "{schema}"')     # SET, not a startup option: poolers drop those
        dbapi_conn.execute("SET statement_timeout = '15s'")
        dbapi_conn.commit()

    return eng.execution_options(postgresql_readonly=True) if read_only else eng


def ro_engine(path=None):
    """SQLAlchemy engine whose connections all come from ro_connect() (cached per path)."""
    if path is None and postgres_url():
        url = postgres_url()
        if url not in _ENGINES:
            _ENGINES[url] = pg_engine(url)                          # read-only transactions
        return _ENGINES[url]
    path = Path(path or DB_PATH).resolve()
    if path not in _ENGINES:
        _ENGINES[path] = create_engine("sqlite://", creator=lambda: ro_connect(path), poolclass=NullPool)
    return _ENGINES[path]
