"""Apply SQL migrations in order. Run as a Helm pre-upgrade hook, before any new pod starts.

Safe to run from several places at once: a Postgres advisory lock makes the others wait.
Migrations must be backwards compatible (expand first, contract in a later release),
because old pods keep serving while the new ones roll out.
"""

import os
import pathlib
import sys

import psycopg

MIGRATIONS = pathlib.Path(__file__).parent / "migrations"
LOCK_ID = 727274


def main() -> int:
    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            print(f"applied {path.name}")
        conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
    print("migrations up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
