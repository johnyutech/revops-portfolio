"""Load data/*.csv into Supabase Postgres.

Re-runnable: applies the migration (idempotent), then truncates every table and
reloads it with COPY inside ONE transaction, so a failed run changes nothing and
a second run never creates duplicates.

Usage:
    python src/load_supabase.py           # migrate + reload
    python src/load_supabase.py --reset   # drop the tables first (after a schema change)
"""
from __future__ import annotations

import argparse
import csv

import psycopg

from config import DATA_DIR, MIGRATIONS_DIR, TABLES, require_env


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="drop all tables before migrating")
    args = ap.parse_args()

    with psycopg.connect(require_env("SUPABASE_DB_URL"), connect_timeout=15) as conn:
        with conn.transaction():
            if args.reset:
                conn.execute("drop table if exists hygiene_changes, hygiene_queue, hygiene_runs, "
                             "lead_routing_log, routing_state, "
                             + ", ".join(reversed(TABLES)) + " cascade")
                conn.execute("drop sequence if exists contact_id_seq")
                print("Dropped existing tables")
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                conn.execute(path.read_text())
                print(f"Applied migration {path.name}")

            # cascade also clears Week 2's lead_routing_log; then reset the routing state
            conn.execute("truncate " + ", ".join(TABLES) + " cascade")
            conn.execute("update routing_state set counter = 0")
            conn.execute("select setval('contact_id_seq', 2001, false)")
            with conn.cursor() as cur:
                for table in TABLES:
                    path = DATA_DIR / f"{table}.csv"
                    with path.open() as f:
                        columns = next(csv.reader(f))
                    sql = f"copy {table} ({', '.join(columns)}) from stdin with (format csv, header true)"
                    with cur.copy(sql) as copy, path.open("rb") as f:
                        while chunk := f.read(1 << 16):
                            copy.write(chunk)

        print("\nSupabase row counts:")
        for table in TABLES:
            n = conn.execute(f"select count(*) from {table}").fetchone()[0]
            print(f"  {table:<24}{n:>6}")


if __name__ == "__main__":
    main()
