"""Build the Week 4 dashboard: one self-contained HTML page from Supabase.

Reads v_deal_facts, v_account_health, account_health history, accounts, product usage (seats) and support
tickets, computes the headline metrics per segment with src/gtm_metrics.py, and writes
docs/dashboard/index.html with everything embedded as JSON. No chart library, no CDN: plain SVG + JavaScript,
so it works on GitHub Pages and offline. All data is the synthetic Routelark dataset (already public in data/).

Usage: python src/build_dashboard.py
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

import psycopg
from psycopg.rows import dict_row

from config import AS_OF, ROOT, require_env
from gtm_metrics import Account, is_stale, quarter, red_precision, renewal_grr_by_quarter, trailing_retention
from health.score import add_months
from renewals import load_list, why

OUT = ROOT / "docs" / "dashboard" / "index.html"
TEMPLATE = ROOT / "src" / "dashboard_template.html"
SEGMENTS = ["All", "SMB", "Mid-Market", "Enterprise"]
WINDOW_START = date(2024, 12, 1)


def num(x):
    return None if x is None else float(x)


def headline(seg: str, accounts: list[Account], latest: list[dict], deals: list[dict]) -> dict:
    """Tile and summary numbers for one segment ("All" = every segment)."""
    pick = (lambda s: True) if seg == "All" else (lambda s: s == seg)
    accts = [a for a in accounts if pick(a.segment)]
    health = [h for h in latest if pick(h["segment"])]
    ds = [d for d in deals if pick(d["segment"])]

    horizon = AS_OF + timedelta(days=120)
    renewing = [h for h in health if h["renewal_date"] and AS_OF < h["renewal_date"] <= horizon]
    red = [h for h in renewing if h["band"] == "red"]

    open_ = [d for d in ds if not d["is_closed"] and d["amount"] is not None]
    cleanup = [d for d in open_ if is_stale(d["last_activity_date"], AS_OF) or d["close_date"] < AS_OF]
    won = [d for d in ds if d["is_won"]]
    q4 = lambda y: sum(float(d["amount"] or 0) for d in won if quarter(d["close_date"]) == f"{y}-Q4")  # noqa: E731

    return {
        "active_arr": sum(a.arr for a in accts if a.status == "active"),
        "active_n": sum(a.status == "active" for a in accts),
        "renewing_n": len(renewing), "renewing_arr": sum(float(h["arr"]) for h in renewing),
        "red_n": len(red), "red_arr": sum(float(h["arr"]) for h in red),
        "retention": trailing_retention(accts, AS_OF),
        "grr_quarters": renewal_grr_by_quarter(accts, WINDOW_START, AS_OF),
        "open": sum(float(d["amount"]) for d in open_), "open_n": len(open_),
        "cleanup": sum(float(d["amount"]) for d in cleanup), "cleanup_n": len(cleanup),
        "past_due_n": sum(d["close_date"] < AS_OF for d in open_),
        "no_amount_n": sum(not d["is_closed"] and d["amount"] is None for d in ds),
        "q4_to_date": q4(AS_OF.year), "q4_last_year": q4(AS_OF.year - 1),
    }


def main() -> None:
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        deal_rows = conn.execute("select * from v_deal_facts order by id").fetchall()
        latest = conn.execute("select * from v_account_health order by score, account_id").fetchall()
        accounts = {r["id"]: Account(r["id"], r["segment"], r["status"], float(r["arr"]), r["contract_start"],
                                     r["renewal_date"], r["churn_date"])
                    for r in conn.execute("select * from accounts where status in ('active', 'churned')")}
        for r in conn.execute("select account_id, month, seats_purchased from product_usage_monthly"):
            if r["account_id"] in accounts:
                accounts[r["account_id"]].seats[r["month"]] = r["seats_purchased"]
        queue = load_list(conn)      # the same 25-account list as RENEWALS.md and the Slack alert
        last_csat = {r["account_id"]: r for r in conn.execute(
            "select distinct on (account_id) account_id, csat, created_at::date as day from support_tickets "
            "where csat is not null and created_at::date <= %s order by account_id, created_at desc", (AS_OF,))}
        bands: dict[str, dict] = {}
        hist: dict[str, dict[str, int]] = {}
        last_month = max(r["month"] for r in latest)
        first_month = add_months(last_month, -11)
        for r in conn.execute("select account_id, month, score, band from account_health"):
            bands.setdefault(r["account_id"], {})[r["month"]] = r["band"]
            if r["month"] >= first_month:
                hist.setdefault(r["account_id"], {})[r["month"].isoformat()] = r["score"]

    acct_list = list(accounts.values())
    metrics = {seg: headline(seg, acct_list, latest, deal_rows) for seg in SEGMENTS}
    precision = red_precision(bands, {a.id: a.churn for a in acct_list}, last_month)

    months = [add_months(first_month, k).isoformat() for k in range(12)]
    deals = [[d["segment"], d["source"], d["rep"], d["is_closed"], d["is_won"], num(d["amount"]), d["cycle_days"],
              d["close_yq"], d["close_date"].isoformat(), d["last_activity_date"].isoformat(), d["loss_reason"],
              d["created_date"].isoformat()] for d in deal_rows]
    health = [{
        "id": r["account_id"], "name": r["account_name"], "segment": r["segment"], "tier": r["tier"],
        "arr": num(r["arr"]), "renewal": r["renewal_date"].isoformat() if r["renewal_date"] else None,
        "ae": r["ae"], "csm": r["csm"], "score": r["score"], "band": r["band"], "reason": r["reason"],
        "tickets": r["tickets_90d"], "high": r["high_tickets_90d"],
        "csat": last_csat[r["account_id"]]["csat"] if r["account_id"] in last_csat else None,
        "csat_day": last_csat[r["account_id"]]["day"].isoformat() if r["account_id"] in last_csat else None,
        "hist": [hist.get(r["account_id"], {}).get(m) for m in months],
    } for r in latest]

    data = {"asOf": AS_OF.isoformat(), "built": date.today().isoformat(), "months": months,
            "deals": deals, "accounts": health, "queue": [{
                "name": r["account_name"], "segment": r["segment"], "arr": num(r["arr"]), "renewal": r["renewal_date"].isoformat(),
                "days": r["days_left"], "why": r["why_listed"], "detail": r["evidence"] or why(r), "band": r["health_band"],
                "score": r["health_score"], "active": r["active_users"], "seats": r["seats"],
                "talked": r["last_conversation"].isoformat() if r["last_conversation"] else None, "csm": r["csm"],
                "next": r["next_step"], "due": r["due"] or None} for r in queue],
             "metrics": metrics, "precision": precision}
    payload = json.dumps(data, separators=(",", ":"), default=str).replace("</", "<\\/")
    page = TEMPLATE.read_text().replace("/*__DATA__*/null", payload)
    m = metrics["All"]
    print(f"  red ARR renewing in 120 days ${m['red_arr']:,.0f} ({m['red_n']}) · active ARR ${m['active_arr']:,.0f} · "
          f"T12M GRR {m['retention']['grr']:.1%} · healthy pipeline ${m['open'] - m['cleanup']:,.0f} of ${m['open']:,.0f}")
    # Leave the page alone when only the build date would change, so the weekly run commits real changes only.
    if OUT.exists() and re.sub(r'"built":"[\d-]+"', "", OUT.read_text()) == re.sub(r'"built":"[\d-]+"', "", page):
        print(f"{OUT.relative_to(ROOT)} unchanged: data and template are the same as the last build")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page)
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(deals)} deals, {len(health)} active accounts")


if __name__ == "__main__":
    main()
