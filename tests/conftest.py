"""PostgreSQL 16 test harness.

The suite runs against a REAL PostgreSQL instance -- the migration, the
append-only trigger and the partial unique index are part of what is being
verified, so SQLite would prove nothing.

Point TEST_DATABASE_URL at a PostgreSQL 16 database that the test user may
create schemas in::

    export TEST_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db
    pytest -q

Each session works in a dedicated schema (TEST_DB_SCHEMA, default pid2404_test)
that is dropped and re-created, so no other data is touched.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db
from app.core.clock import FrozenClock
from app.core.config import Settings
from app.core.db import build_engine
from app.core.iam import InMemoryDirectory
from app.core.notify import InMemoryNotifier
from app.main import create_app
from app.services.routing import seed_approval_routes
from tests.helpers import (
    BASE_TIME,
    DIRECTOR,
    ORG,
    REP_USER,
    SALES_MANAGER,
    SITE_MANAGER,
)

ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = (
    os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL") or ""
).strip()
TEST_SCHEMA = os.environ.get("TEST_DB_SCHEMA", "pid2404_test").strip()

TABLES = (
    "sales_outbox",
    "sales_quote_approval_steps",
    "sales_quote_approvals",
    "sales_quotes",
    "sales_approval_routes",
)


# Offline-only selections (tests/test_timeout_policy_offline.py) must stay runnable
# with no database configured, so the hard stop lives in the engine fixture: the
# database tests fail with a clear message instead of blocking collection of the
# pure ones.
def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "offline: runs with no PostgreSQL configured")


@pytest.fixture(scope="session")
def engine():
    if not TEST_DATABASE_URL:
        pytest.fail(
            "TEST_DATABASE_URL (or DATABASE_URL) must point at a PostgreSQL 16 database",
            pytrace=False,
        )
    admin = build_engine(TEST_DATABASE_URL)
    admin = admin.execution_options(isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text('DROP SCHEMA IF EXISTS "' + TEST_SCHEMA + '" CASCADE'))
        connection.execute(text('CREATE SCHEMA "' + TEST_SCHEMA + '"'))

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    # configparser interpolates %; a percent-encoded password (e.g. %23) must be
    # escaped on the way in so that alembic reads back the original URL.
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    cfg.set_main_option("app_schema", TEST_SCHEMA)
    command.upgrade(cfg, "head")

    eng = build_engine(TEST_DATABASE_URL, schema=TEST_SCHEMA)
    yield eng
    eng.dispose()
    admin.dispose()


@pytest.fixture()
def db_session_factory(engine):
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with engine.begin() as connection:
        connection.execute(
            text("TRUNCATE TABLE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE")
        )
    with factory() as session:
        seed_approval_routes(session)
        session.commit()
    return factory


@pytest.fixture()
def db(db_session_factory):
    session = db_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def clock() -> FrozenClock:
    return FrozenClock(BASE_TIME)


@pytest.fixture()
def notifier() -> InMemoryNotifier:
    return InMemoryNotifier()


@pytest.fixture()
def iam() -> InMemoryDirectory:
    directory = InMemoryDirectory()
    directory.bind(ORG, "rep", REP_USER)
    directory.bind(ORG, "sales_manager", SALES_MANAGER)
    directory.bind(ORG, "site_manager", SITE_MANAGER)
    directory.bind(ORG, "regional_director", DIRECTOR)
    return directory


@pytest.fixture()
def settings() -> Settings:
    return Settings(database_url=TEST_DATABASE_URL, app_env="test")


@pytest.fixture()
def app(db_session_factory, clock, notifier, iam, settings):
    application = create_app(
        settings=settings, clock=clock, notifier=notifier, iam=iam
    )

    def override_get_db():
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    application.dependency_overrides[get_db] = override_get_db
    return application


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client
