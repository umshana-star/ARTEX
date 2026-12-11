"""Start a private Postgres server for local test runs (test-only helper).

Docker is not needed and no root is needed: the `pgserver` wheel ships the
Postgres binaries. This is not part of a deployment; production uses the
`postgres` container in infra/docker-compose.yml.

    pip install pgserver
    python scripts/local_postgres.py --data-dir /tmp/artex-pg --database artex_test

It prints ARTEX_TEST_DATABASE_URL and serves until Ctrl-C.
"""
from __future__ import annotations

import argparse
import pathlib
import time


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="/tmp/artex-pg")
    parser.add_argument("--database", default="artex_test")
    args = parser.parse_args()

    import pgserver  # test-only dependency
    import psycopg

    data = pathlib.Path(args.data_dir)
    data.parent.mkdir(parents=True, exist_ok=True)
    server = pgserver.get_server(data, cleanup_mode=None)
    print(f"server started (pid {server.get_pid()})", flush=True)
    admin = f"postgresql://postgres@/postgres?host={data}"
    with psycopg.connect(admin, autocommit=True) as conn:
        try:
            conn.execute(f'CREATE DATABASE "{args.database}"')
        except psycopg.errors.DuplicateDatabase:
            pass
    url = f"postgresql+psycopg://postgres@/{args.database}?host={data}"
    print(f"ARTEX_TEST_DATABASE_URL='{url}'", flush=True)
    print("Postgres is running. Ctrl-C stops it.", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
