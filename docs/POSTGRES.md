# Postgres for ARTEX

SQLite stays the default for a laptop: `ARTEX_DATABASE_URL` unset means
`sqlite:///./artex.db`. Postgres is the supported production database. The
schema is built only by Alembic, never by `create_all`.

## Connection string

```
ARTEX_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE
```

The `+psycopg` part selects psycopg 3, the pinned driver in
`backend/requirements.txt` (`psycopg[binary]==3.2.3`). Compose uses
`postgresql+psycopg://artex:…@postgres:5432/artex`.

## Pool settings

Read at import time in `artex/db.py`; SQLite ignores them.

| Setting | Env var | Default | What it does |
| --- | --- | --- | --- |
| `pool_size` | `ARTEX_DB_POOL_SIZE` | 5 | Open connections kept per worker process. |
| `max_overflow` | `ARTEX_DB_MAX_OVERFLOW` | 10 | Extra connections allowed under load, then closed. |
| `pool_recycle` | `ARTEX_DB_POOL_RECYCLE` | 1800 s | A connection older than this is replaced, so a proxy idle timeout can not kill it silently. |
| `pool_pre_ping` | `ARTEX_DB_POOL_PRE_PING` | `true` | A cheap check before use; a dead connection is replaced instead of failing a request. |
| `pool_timeout` | — | 30 s | How long a request waits for a free connection before it errors. |

`max_connections` on the server must be at least
`workers × (pool_size + max_overflow)`.

## Migrations

One command, from `backend/`:

```bash
ARTEX_DATABASE_URL=postgresql+psycopg://artex:secret@localhost:5432/artex \
  alembic upgrade head
```

The chain is `0001_baseline` → `0006_phase6_traffic`. `alembic current` shows
the stamped revision. The API container runs the same upgrade during startup
because compose sets `ARTEX_RUN_MIGRATIONS=1`; that path calls
`artex.migrate.upgrade_database()`, which is the same Alembic command.

`create_all` is limited to a throwaway SQLite database outside production. Any
Postgres database, in any environment, must be built by the chain.

## Tests against Postgres

The suite reads `ARTEX_TEST_DATABASE_URL`. When it is set, the session fixture
drops and recreates the `public` schema and rebuilds it with the Alembic chain,
so the tests run on the migrated schema.

```bash
cd backend
ARTEX_TEST_DATABASE_URL='postgresql+psycopg://artex:artex@127.0.0.1:5432/artex_test' \
  python -m pytest -q
```

No Docker and no root? `scripts/local_postgres.py` starts a private Postgres
server from the `pgserver` wheel (test-only helper, not a requirement):

```bash
pip install pgserver
python scripts/local_postgres.py --data-dir /tmp/artex-pg --database artex_test
# prints ARTEX_TEST_DATABASE_URL; Ctrl-C stops it
```

CI does the same thing with a `postgres:16` service container.

## What differs from SQLite

- Boolean columns are real `BOOLEAN` in the migrations. Five ORM columns
  (`jobs.cancel_requested` and the four `http_exchanges.*_capped`/`*_omitted`
  flags) were declared `Integer` and failed on Postgres with
  `column … is of type boolean but expression is of type integer`. They are now
  `Boolean`, and the full suite passes on both backends.
- `evidence.data` is `TEXT` (it holds an AES-GCM envelope). The `0006` revision
  alters the column in place on both backends.
- SQLite allows one writer at a time. Postgres does not, but the queue and tests
  were written for the SQLite limit, so they still pass.
