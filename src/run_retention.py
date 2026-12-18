"""Run the saved retention queries and print each result as a table.

Usage:
    python src/run_retention.py            # all of them
    python src/run_retention.py q03 07     # only files whose name starts with these
"""
from __future__ import annotations

import sys

import psycopg

from config import ROOT, require_env

QUERY_DIR = ROOT / "analysis" / "retention"


def query_files() -> list:
    return sorted(QUERY_DIR.glob("*.sql")) + sorted((QUERY_DIR / "exec").glob("*.sql"))


def fmt(v) -> str:
    return "" if v is None else str(v)


def main() -> None:
    want = sys.argv[1:]
    files = [f for f in query_files() if not want or any(f.name.startswith(w) for w in want)]
    if not files:
        sys.exit(f"No query matches {' '.join(want)}")
    with psycopg.connect(require_env("SUPABASE_DB_URL")) as conn:
        conn.read_only = True
        for f in files:
            cur = conn.execute(f.read_text())
            head = [c.name for c in cur.description]
            rows = [[fmt(v) for v in r] for r in cur.fetchall()]
            width = [max(len(x) for x in col) for col in zip(head, *rows)]
            print(f"\n== {f.relative_to(QUERY_DIR)}")
            for r in (head, *rows):
                print("  ".join(x.ljust(w) for x, w in zip(r, width)).rstrip())


if __name__ == "__main__":
    main()
