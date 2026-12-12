"""Test fixtures — isolate DB to a temp SQLite file, force offline AI mode."""
from __future__ import annotations

import os
import tempfile

# Must be set before artex modules import (config/db read at import time).
# Default is a throwaway SQLite file. Set ARTEX_TEST_DATABASE_URL to run the same
# suite against Postgres (CI does this; see docs/POSTGRES.md).
_EXTERNAL_DB = os.environ.get("ARTEX_TEST_DATABASE_URL")
if _EXTERNAL_DB:
    os.environ["ARTEX_DATABASE_URL"] = _EXTERNAL_DB
else:
    _tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    _tmp.close()
    os.environ["ARTEX_DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["ARTEX_AI_MODE"] = "offline"
os.environ["ARTEX_ENV"] = "test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from artex.auth.service import create_account, ensure_operator  # noqa: E402
from artex.auth.throttle import get_login_throttle  # noqa: E402
from artex.db import SessionLocal, init_db  # noqa: E402
from artex.main import app  # noqa: E402

OPERATOR_USER = "operator"
OPERATOR_PASSWORD = "op-pass-123"
REVIEWER_USER = "reviewer"
REVIEWER_PASSWORD = "rev-pass-123"


def _reset_postgres() -> None:
    """Empty the test database, then build it with the Alembic chain."""
    from sqlalchemy import create_engine, text

    from artex.config import get_settings
    from artex.migrate import current_revision, upgrade_database

    url = get_settings().database_url
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()
    upgrade_database(url)
    assert current_revision(url) is not None, "the test database was not migrated"


@pytest.fixture(scope="session", autouse=True)
def _db():
    if _EXTERNAL_DB:
        _reset_postgres()
    else:
        init_db()
    yield


@pytest.fixture(autouse=True)
def _clean_throttle():
    get_login_throttle().clear()
    yield
    get_login_throttle().clear()


@pytest.fixture
def client():
    """Unauthenticated client (for gate / negative tests)."""
    return TestClient(app)


@pytest.fixture
def operator_client():
    """Client logged in as the designated operator (session cookie set)."""
    s = SessionLocal()
    try:
        ensure_operator(s, OPERATOR_USER, OPERATOR_PASSWORD)
    finally:
        s.close()
    c = TestClient(app)
    r = c.post("/operator/login",
               json={"username": OPERATOR_USER, "password": OPERATOR_PASSWORD})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def reviewer_client():
    """Client logged in as an authenticated non-operator (read-only role)."""
    s = SessionLocal()
    try:
        from artex.auth.service import get_account_by_username
        if get_account_by_username(s, REVIEWER_USER) is None:
            create_account(s, REVIEWER_USER, REVIEWER_PASSWORD, is_operator=False)
    finally:
        s.close()
    c = TestClient(app)
    r = c.post("/operator/login",
               json={"username": REVIEWER_USER, "password": REVIEWER_PASSWORD})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def db_session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()
