"""Score customer health for every active and churned account, every month with usage, into account_health.

Churned accounts are scored too, so the validator can backtest: would the score have warned before they left?
Re-runnable: the table is rewritten in one transaction.

Usage: python src/health_score.py
"""
from __future__ import annotations

from collections import defaultdict

import psycopg

from config import require_env
from health.score import Ticket, Usage, score_account


def main() -> None:
    with psycopg.connect(require_env("SUPABASE_DB_URL")) as conn:
        accounts = dict(conn.execute("select id, status from accounts where status in ('active', 'churned')"))
        usage: dict[str, list[Usage]] = defaultdict(list)
        for a, month, seats, active, d, m, r in conn.execute(
                "select account_id, month, seats_purchased, active_users, dispatch_board_adoption, "
                "mobile_app_adoption, route_optimization_adoption from product_usage_monthly"):
            usage[a].append(Usage(month, seats, active, float(d + m + r) / 3))
        tickets: dict[str, list[Ticket]] = defaultdict(list)
        for a, created, priority, csat in conn.execute(
                "select account_id, created_at::date, priority, csat from support_tickets"):
            tickets[a].append(Ticket(created, priority, csat))

        rows = []
        for a in accounts:
            for u in usage.get(a, []):
                h = score_account(usage[a], tickets[a], u.month)
                rows.append((a, h.month, h.score, h.band, h.utilization, h.usage_trend, h.adoption,
                             h.tickets_90d, h.high_tickets_90d, h.csat_90d, h.reason))
        with conn.transaction():
            conn.execute("delete from account_health")
            with conn.cursor() as cur:
                cur.executemany(
                    "insert into account_health (account_id, month, score, band, utilization, usage_trend, adoption, "
                    "tickets_90d, high_tickets_90d, csat_90d, reason) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)
        latest = conn.execute("select band, count(*), sum(arr) from v_account_health group by band").fetchall()

    print(f"Scored {len(rows)} account-months for {len(accounts)} accounts.")
    bands = {b: (n, arr) for b, n, arr in latest}
    print("Active accounts now: " + " · ".join(
        f"{b} {bands.get(b, (0, 0))[0]} (${float(bands.get(b, (0, 0))[1] or 0) / 1e6:.2f}M ARR)"
        for b in ("green", "yellow", "red")))


if __name__ == "__main__":
    main()
