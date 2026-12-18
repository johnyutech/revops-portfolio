"""Write the Tableau extracts: CSVs in tableau/ from the same Supabase views the code dashboard reads.

Tableau Public can't connect to Postgres, so the workbook is built on these files. Row-level data is left raw
so the calculated fields in tableau/BUILD_GUIDE.md do the work; the two things that are awkward in Tableau
(ARR rebuilt from seats for retention, and the Wilson range) come precomputed, plus a KPI file to reconcile
every headline number against the live dashboard.

Usage: python src/export_tableau.py
"""
from __future__ import annotations

import csv
from datetime import timedelta

import psycopg
from psycopg.rows import dict_row

from build_dashboard import SEGMENTS, WINDOW_START, headline
from config import AS_OF, ROOT, require_env
from gtm_metrics import Account, renewal_grr_by_quarter, wilson

OUT = ROOT / "tableau"


def write(name: str, rows: list[dict]) -> None:
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"  tableau/{name}: {len(rows)} rows")


def main() -> None:
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        deals = conn.execute("select * from v_deal_facts order by id").fetchall()
        latest = conn.execute("select * from v_account_health order by account_id").fetchall()
        accounts = {r["id"]: Account(r["id"], r["segment"], r["status"], float(r["arr"]), r["contract_start"],
                                     r["renewal_date"], r["churn_date"])
                    for r in conn.execute("select * from accounts where status in ('active', 'churned')")}
        for r in conn.execute("select account_id, month, seats_purchased from product_usage_monthly"):
            if r["account_id"] in accounts:
                accounts[r["account_id"]].seats[r["month"]] = r["seats_purchased"]
        last_csat = {r["account_id"]: r for r in conn.execute(
            "select distinct on (account_id) account_id, csat, created_at::date as day from support_tickets "
            "where csat is not null and created_at::date <= %s order by account_id, created_at desc", (AS_OF,))}
        history = conn.execute(
            "select h.account_id, a.name as account_name, a.segment, a.status, h.month, h.score, h.band "
            "from account_health h join accounts a on a.id = h.account_id order by h.account_id, h.month").fetchall()

    OUT.mkdir(exist_ok=True)
    print(f"Writing Tableau extracts (data as of {AS_OF})")

    write("deals.csv", [{k: d[k] for k in (
        "id", "account_id", "account_name", "rep", "segment", "source", "tier", "stage", "amount", "created_date",
        "close_date", "last_activity_date", "is_closed", "is_won", "loss_reason", "cycle_days", "close_yq")}
        for d in deals])

    write("account_health.csv", [{
        "account_id": r["account_id"], "account_name": r["account_name"], "segment": r["segment"], "tier": r["tier"],
        "arr": r["arr"], "renewal_date": r["renewal_date"], "ae": r["ae"], "csm": r["csm"], "score": r["score"],
        "band": r["band"], "reason": r["reason"], "utilization": r["utilization"], "usage_trend": r["usage_trend"],
        "adoption": r["adoption"], "tickets_90d": r["tickets_90d"], "high_tickets_90d": r["high_tickets_90d"],
        "last_csat": last_csat[r["account_id"]]["csat"] if r["account_id"] in last_csat else None,
        "last_csat_date": last_csat[r["account_id"]]["day"] if r["account_id"] in last_csat else None,
    } for r in latest])

    red_now = {r["account_id"] for r in latest if r["band"] == "red"}
    first = max(r["month"] for r in history).replace(day=1)
    first = first.replace(year=first.year - 1, month=first.month + 1) if first.month < 12 else first.replace(month=1)
    write("health_history.csv", [{
        **{k: r[k] for k in ("account_id", "account_name", "segment", "month", "score", "band")},
        "group": "Red today" if r["account_id"] in red_now else "Others",
    } for r in history if r["status"] == "active" and r["month"] >= first])

    acct_list = list(accounts.values())
    grr_rows = []
    for seg in SEGMENTS:
        accts = acct_list if seg == "All" else [a for a in acct_list if a.segment == seg]
        for q in renewal_grr_by_quarter(accts, WINDOW_START, AS_OF):
            if q["quarter"] >= "2025-Q1":
                grr_rows.append({"segment": seg, **q, "up_arr": round(q["up_arr"], 2),
                                 "grr": None if q["grr"] is None else round(q["grr"], 4)})
    write("renewal_quarters.csv", grr_rows)

    reps = []
    for rep in sorted({d["rep"] for d in deals}):
        mine = [d for d in deals if d["rep"] == rep]
        seg = mine[0]["segment"]
        rest = [d for d in deals if d["segment"] == seg and d["rep"] != rep]
        w, c = sum(d["is_won"] for d in mine), sum(d["is_closed"] for d in mine)
        rw, rc = sum(d["is_won"] for d in rest), sum(d["is_closed"] for d in rest)
        lo, hi = wilson(w, c)
        reps.append({"rep": rep, "segment": seg, "closed": c, "won": w, "win_rate": round(w / c, 4),
                     "range90_low": round(lo, 4), "range90_high": round(hi, 4), "rest_win_rate": round(rw / rc, 4),
                     "gap_pts": round(100 * (w / c - rw / rc), 1), "within_chance": lo <= rw / rc <= hi})
    write("rep_scorecard.csv", reps)

    kpis = []
    for seg in SEGMENTS:
        m = headline(seg, acct_list, latest, deals)
        r = m["retention"]
        for k, v in (("red_arr_renewing_120d", m["red_arr"]), ("red_accounts_renewing_120d", m["red_n"]),
                     ("arr_renewing_120d", m["renewing_arr"]), ("active_arr", m["active_arr"]),
                     ("active_accounts", m["active_n"]), ("grr_12m", r["grr"]), ("logo_churn_12m", r["logo_churn"]),
                     ("nrr_seat_proxy_12m", r["nrr_seat_proxy"]), ("open_pipeline", m["open"]),
                     ("needs_cleanup_pipeline", m["cleanup"]), ("healthy_pipeline", m["open"] - m["cleanup"]),
                     ("q4_bookings_to_date", m["q4_to_date"]), ("q4_bookings_last_year", m["q4_last_year"])):
            kpis.append({"segment": seg, "metric": k, "value": round(v, 4) if isinstance(v, float) else v})
    write("kpis.csv", kpis)
    print(f"  renewal window: after {AS_OF} through {AS_OF + timedelta(days=120)}")


if __name__ == "__main__":
    main()
