"""Weekly Slack alert: red-health accounts renewing in the next 120 days, ranked for the CSMs.

Same list and order as the dashboard's call list: ARR at risk per day left = ARR x (1 - score/100) / days to renewal.
Reads v_account_health, so run src/health_score.py first.

Usage:
    python src/renewal_alert.py            # post to Slack (needs SLACK_WEBHOOK_URL)
    python src/renewal_alert.py --dry-run  # print the message only
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

import psycopg
import requests
from psycopg.rows import dict_row

from config import AS_OF, has_env, require_env

DASHBOARD_URL = "https://johnyutech.github.io/revops-portfolio/dashboard/"
HORIZON_DAYS = 120
MAX_LINES = 10


def money(v: float) -> str:
    return f"${v / 1e6:.2f}M" if v >= 1e6 else f"${v / 1e3:.0f}k" if v >= 1e4 else f"${v / 1e3:.1f}k" if v >= 1e3 else f"${v:.0f}"


def at_risk(rows: list[dict], as_of: date, horizon_days: int = HORIZON_DAYS) -> list[dict]:
    """Red accounts renewing after as_of and within the horizon, most urgent first."""
    end = as_of + timedelta(days=horizon_days)
    red = [r for r in rows if r["band"] == "red" and r["renewal_date"] and as_of < r["renewal_date"] <= end]
    return sorted(red, key=lambda r: -float(r["arr"]) * (1 - r["score"] / 100) / max(1, (r["renewal_date"] - as_of).days))


def render_alert(rows: list[dict], as_of: date, url: str = DASHBOARD_URL) -> str:
    red = at_risk(rows, as_of)
    if not red:
        return (f":large_green_circle: *Renewals at risk:* no red account renews in the next {HORIZON_DAYS} days "
                f"(data as of {as_of:%b %-d, %Y}). <{url}|Open the dashboard>")
    total = sum(float(r["arr"]) for r in red)
    lines = [f":red_circle: *Renewals at risk: {money(total)} ARR across {len(red)} red "
             f"account{'s' if len(red) != 1 else ''} renewing in the next {HORIZON_DAYS} days* (data as of {as_of:%b %-d, %Y})",
             "Most urgent first (ARR at risk per day left):"]
    for r in red[:MAX_LINES]:
        days = (r["renewal_date"] - as_of).days
        urgent = " :rotating_light: exec call this week" if days <= 45 else ""
        lines.append(f"• *{r['account_name']}* ({r['segment']}) {money(float(r['arr']))} · renews "
                     f"{r['renewal_date']:%b %-d} ({days}d) · score {r['score']} · {r['reason']} · CSM {r['csm'] or 'unassigned'}{urgent}")
    if len(red) > MAX_LINES:
        lines.append(f"…and {len(red) - MAX_LINES} more on the dashboard.")
    lines.append(f"<{url}|Open the dashboard> for tickets, CSAT and a suggested next step per account.")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the message, don't post it")
    args = ap.parse_args()
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        rows = conn.execute("select account_name, segment, arr, renewal_date, score, band, reason, csm "
                            "from v_account_health").fetchall()
    text = render_alert(rows, AS_OF)
    print(text)
    if args.dry_run or not has_env("SLACK_WEBHOOK_URL"):
        print("\n(Slack skipped)")
        return
    r = requests.post(require_env("SLACK_WEBHOOK_URL"), json={"text": text}, timeout=15)
    print(f"\nSlack: {r.status_code}")
    r.raise_for_status()


if __name__ == "__main__":
    main()
