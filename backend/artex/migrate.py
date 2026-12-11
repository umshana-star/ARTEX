"""Apply the Alembic chain from code.

The API container calls `upgrade_database()` at startup when
`ARTEX_RUN_MIGRATIONS=1`, so a fresh Postgres database is created by the same
revisions an operator would run by hand (`alembic upgrade head`). Tests use the
same function, so the schema under test is the migrated schema, not `create_all`.
"""
from __future__ import annotations

import os
from pathlib import Path

from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config(url: str) -> Config:
    """Build an Alembic config that targets `url` and this repository's migrations."""
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def upgrade_database(url: str) -> None:
    """Bring `url` to the latest revision. Safe to call more than once."""
    # migrations/env.py reads this variable, so the command and the app agree.
    os.environ["ARTEX_DATABASE_URL"] = url
    command.upgrade(alembic_config(url), "head")


def current_revision(url: str) -> str | None:
    """The revision stamped in the database, or None when it has no Alembic table."""
    from sqlalchemy import create_engine, text

    engine = create_engine(url, poolclass=None)
    try:
        with engine.connect() as conn:
            return conn.execute(
                text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 — no table means "not migrated yet"
        return None
    finally:
        engine.dispose()
