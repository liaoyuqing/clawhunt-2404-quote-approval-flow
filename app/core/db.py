"""Engine and session wiring (PostgreSQL 16 + psycopg 3)."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def build_engine(url: str, schema: str | None = None, *, echo: bool = False) -> Engine:
    """Create an engine, optionally pinned to a PostgreSQL schema.

    Tests and CI run in a throw-away schema; production uses the default
    search_path.
    """
    connect_args: dict[str, object] = {}
    if schema:
        connect_args["options"] = "-csearch_path=" + schema + ",public"
    return create_engine(
        url, connect_args=connect_args, pool_pre_ping=True, future=True, echo=echo
    )


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = Settings.load()
        _engine = build_engine(settings.database_url, settings.app_schema)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            expire_on_commit=False,
            future=True,
        )
    return _session_factory


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
