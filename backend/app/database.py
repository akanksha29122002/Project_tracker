"""Database engine / session management.

Neon PostgreSQL is the primary datastore. For tests (and when DATABASE_URL is
absent) callers may pass a SQLite URL. Models use the generic SQLAlchemy JSON
type so they run on both engines.
"""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    connect_args: dict = {}
    kwargs: dict = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        # Neon: recycle connections so pooler timeouts don't surface as errors.
        kwargs["pool_recycle"] = 300
        # Keep Render startup/health checks from hanging on an unreachable DB.
        connect_args["connect_timeout"] = 10
    return create_engine(url, connect_args=connect_args, **kwargs)


# The default engine uses the configured Neon URL. It is created lazily-safe:
# if DATABASE_URL is empty we still build an engine object but never connect
# until a request/route actually touches the DB, so the app can boot for docs.
_DEFAULT_URL = settings.normalized_database_url or "sqlite+pysqlite:///./local_dev.db"
engine = _make_engine(_DEFAULT_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Safe to call repeatedly (idempotent)."""
    from . import models  # noqa: F401  (register mappers)

    Base.metadata.create_all(bind=engine)
