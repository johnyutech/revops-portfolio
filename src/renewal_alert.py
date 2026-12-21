"""Weekly Slack alert: the renewals that need a person now, most urgent first.

Same list, order and next steps as the dashboard and RENEWALS.md (src/renewals.py). Reads the latest health scores, so run
src/health_score.py first. Ends with the accounts that moved to Call now since last month (src/account_signals.py).

Usage:
    python src/renewal_alert.py            # post to Slack (needs SLACK_WEBHOOK_URL)
    python src/renewal_alert.py --dry-run  # print the message only
"""
from __future__ import annotations

import argparse
from datetime import date

import psycopg
import requests
from psycopg.rows import dict_row

from config import AS_OF, has_env, require_env
import account_signals as signals
from intel.rules import CALL_RISK, newly_called
from renewals import load_list, why

DASHBOARD_URL = "https://johnyutech.github.io/revops-portfolio/dashboard/"
MAX_LINES = 10


def money(v: float) -> str:
    return f"${v / 1e6:.2f}M" if v >= 1e6 else f"${int(v / 1e3 + 0.5)}k" if v >= 1e4 else f"${v / 1e3:.1f}k" if v >= 1e3 else f"${v:.0f}"


MAX_NEW = 5


def new_calls_line(new: list[tuple[str, str]]) -> str | None:
    """new: (account name, 'risk' or 'expansion') that moved to Call now since the last monthly score."""
    if not new:
        return None
    names = ", ".join(f"{n} ({why})" for n, why in new[:MAX_NEW]) + (f" and {len(new) - MAX_NEW} more" if len(new) > MAX_NEW else "")
    return f":new: *Moved to Call now since last month:* {names}. In HubSpot, sort companies by _Signals: call order_."


def render_alert(rows: list[dict], as_of: date, url: str = DASHBOARD_URL, new: list[tuple[str, str]] | None = None) -> str:
    """rows: the renewal list, already in order. new: accounts that just moved to Call now (account signals)."""
    extra = new_calls_line(new or [])
    if not rows:
        return (f":large_green_circle: *Renewals:* none needs a person this week "
                f"(data as of {as_of:%b %-d, %Y}). <{url}|Open the dashboard>") + (f"\n{extra}" if extra else "")
    risk = [r for r in rows if r["why_listed"] != "size only"]
    total = lambda rs: money(sum(float(r["arr"]) for r in rs))  # noqa: E731
    lines = [f":calendar: *{len(rows)} renewal{'s need' if len(rows) != 1 else ' needs'} a person now: {total(rows)} ARR* "
             f"(data as of {as_of:%b %-d, %Y}). {len(risk)} show risk ({total(risk)}); the rest are $250k+ with no known problem.",
             "Most urgent first (ARR per day left):"]
    for r in rows[:MAX_LINES]:
        dot = ":white_circle:" if r["why_listed"] == "size only" else ":red_circle:"
        lines.append(f"{dot} *{r['account_name']}* {money(float(r['arr']))} · renews {r['renewal_date']:%b %-d} ({r['days_left']}d) · "
                     f"{why(r)} · CSM {r['csm'] or 'unassigned'}\n      → {r['next_step']}"
                     + (f" (by {date.fromisoformat(r['due']):%b %-d})" if r["due"] else ""))
    if len(rows) > MAX_LINES:
        lines.append(f"…and {len(rows) - MAX_LINES} more on the dashboard.")
    if extra:
        lines.append(extra)
    lines.append(f"<{url}|Open the dashboard> for the full list.")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the message, don't post it")
    args = ap.parse_args()
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        rows = load_list(conn)
        data, now, before = signals.load(conn)
    new = [(data.accounts[v.account_id]["name"], "risk" if v.verdict == CALL_RISK else "expansion")
           for v in newly_called(now, before)]
    text = render_alert(rows, AS_OF, new=new)
    print(text)
    if args.dry_run or not has_env("SLACK_WEBHOOK_URL"):
        print("\n(Slack skipped)")
        return
    r = requests.post(require_env("SLACK_WEBHOOK_URL"), json={"text": text}, timeout=15)
    print(f"\nSlack: {r.status_code}")
    r.raise_for_status()


if __name__ == "__main__":
    main()
