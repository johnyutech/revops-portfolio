"""Build the Week 4 dashboard: one self-contained HTML page from the Supabase views.

Reads v_deal_facts and v_account_health (+ account_health history) and writes docs/dashboard/index.html
with the data embedded as JSON. No chart library, no CDN: plain SVG + JavaScript, so it works on GitHub Pages
and offline. All data is the synthetic Routelark dataset (already public in data/*.csv).

Usage: python src/build_dashboard.py
"""
from __future__ import annotations

import json
from datetime import date

import psycopg
from psycopg.rows import dict_row

from config import AS_OF, ROOT, require_env
from health.score import add_months

OUT = ROOT / "docs" / "dashboard" / "index.html"
TEMPLATE = ROOT / "src" / "dashboard_template.html"


def num(x):
    return None if x is None else float(x)


def main() -> None:
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        deals = [[d["segment"], d["source"], d["rep"], d["is_closed"], d["is_won"], num(d["amount"]),
                  d["cycle_days"], d["close_yq"], d["close_date"].isoformat(), d["last_activity_date"].isoformat()]
                 for d in conn.execute("select * from v_deal_facts order by id")]
        latest = conn.execute("select * from v_account_health order by score, account_id").fetchall()
        last_month = max(r["month"] for r in latest)
        first_month = add_months(last_month, -11)
        hist: dict[str, dict[str, int]] = {}
        for r in conn.execute("select h.account_id, h.month, h.score from account_health h "
                              "join accounts a on a.id = h.account_id where a.status = 'active' and h.month >= %s",
                              (first_month,)):
            hist.setdefault(r["account_id"], {})[r["month"].isoformat()] = r["score"]

    months = [add_months(first_month, k).isoformat() for k in range(12)]
    accounts = [{
        "id": r["account_id"], "name": r["account_name"], "segment": r["segment"], "tier": r["tier"],
        "arr": num(r["arr"]), "renewal": r["renewal_date"].isoformat() if r["renewal_date"] else None,
        "ae": r["ae"], "csm": r["csm"], "score": r["score"], "band": r["band"], "reason": r["reason"],
        "util": num(r["utilization"]), "trend": num(r["usage_trend"]), "adoption": num(r["adoption"]),
        "tickets": r["tickets_90d"], "high": r["high_tickets_90d"], "csat": num(r["csat_90d"]),
        "hist": [hist.get(r["account_id"], {}).get(m) for m in months],
    } for r in latest]

    data = {"asOf": AS_OF.isoformat(), "built": date.today().isoformat(), "months": months,
            "deals": deals, "accounts": accounts}
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(TEMPLATE.read_text().replace("/*__DATA__*/null", payload))
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(deals)} deals, {len(accounts)} active accounts, "
          f"health history {months[0]} to {months[-1]}")


if __name__ == "__main__":
    main()
