"""Weekly "Voice of the Customer" digest for Slack: five lines from the Week 5 views, with a link to INSIGHTS.md.

Reads views only, so the weekly job needs no model and costs nothing.

Usage:
    python src/voc_digest.py            # post to Slack (needs SLACK_WEBHOOK_URL)
    python src/voc_digest.py --dry-run  # print the message only
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import timedelta

import psycopg
import requests
from psycopg.rows import dict_row

from config import AS_OF, has_env, require_env
from conversations.taxonomy import CRM_REASON_TO_DRIVER, OFFLINE_SYNC, effective_loss_driver
from insights_report import DRIVER_LABEL, money

INSIGHTS_URL = "https://github.com/johnyutech/revops-portfolio/blob/main/INSIGHTS.md"
SEGMENT_OBJECTION = {"price": "price", "integration_effort": "integration effort", "missing_feature": "missing SMS ETAs"}


def render(convs: list[dict], comp: list[dict], risk: list[dict], url: str = INSIGHTS_URL) -> str:
    sales = [c for c in convs if c["kind"] == "sales_call"]
    sup = [c for c in convs if c["kind"] != "sales_call"]
    lost = [c for c in sales if c["is_closed"] and not c["is_won"]]
    lines = [f":speech_balloon: *Voice of the Customer* · {len(convs)} conversations read (data as of {AS_OF:%b %-d, %Y})"]

    drivers = Counter(effective_loss_driver(c["insight"]) for c in lost if effective_loss_driver(c["insight"]))
    if drivers:
        d, n = drivers.most_common(1)[0]
        lost_arr = sum(float(c["amount"] or 0) for c in lost if effective_loss_driver(c["insight"]) == d)
        mismatch = sum(1 for c in lost if c["loss_reason"] and effective_loss_driver(c["insight"])
                       and CRM_REASON_TO_DRIVER.get(c["loss_reason"]) != effective_loss_driver(c["insight"]))
        blank = sum(1 for c in lost if not c["loss_reason"])
        lines.append(f"• *Top loss driver:* {DRIVER_LABEL.get(d, d)}, {n} of {len(lost)} lost deals ({money(lost_arr)}). "
                     f"The CRM loss reason disagrees with the call on {mismatch} deals and is blank on {blank}.")

    by_seg = []
    for g in ("SMB", "Mid-Market", "Enterprise"):
        calls = [c for c in sales if c["segment"] == g]
        cnt = Counter(o["category"] for c in calls for o in {o["category"]: o for o in c["insight"]["objections"]}.values()
                      if o["category"] in SEGMENT_OBJECTION)
        if cnt:
            cat, n = cnt.most_common(1)[0]
            by_seg.append(f"{g} {SEGMENT_OBJECTION[cat]} ({n}/{len(calls)})")
    if by_seg:
        lines.append("• *Top objection by segment:* " + " · ".join(by_seg))

    named = [r for r in comp if r["competitor"] != "(no competitor)"]
    if named:
        lines.append("• *Head-to-head:* " + " · ".join(
            f"{r['competitor']} {r['won']}W/{r['lost']}L, {r['open_deals']} open ({money(r['open_pipeline'])})" for r in named)
            + ". Small n, directional only.")

    sync = [c for c in sup if any(f["theme"] == OFFLINE_SYNC for f in c["insight"]["product_feedback"])]
    live = {c["account_id"]: c for c in sync if c["account_status"] == "active"}
    soon = [c for c in live.values() if c["renewal_date"] and c["renewal_date"] <= AS_OF + timedelta(days=120)]
    lines.append(f"• *Churn theme:* mobile app offline sync, raised by {len(sync)} accounts "
                 f"({sum(c['account_status'] == 'churned' for c in sync)} since churned). {len(live)} active ones "
                 f"hold {money(sum(float(c['arr']) for c in live.values()))} ARR, {len(soon)} renewing within 120 days.")

    hidden = [r for r in risk if r["health_band"] == "green" and r["churn_risk"] in ("medium", "high")]
    if hidden:
        lines.append(f"• :warning: *Risk usage can't see:* {len(hidden)} green-health accounts "
                     f"({money(sum(float(r['arr']) for r in hidden))}) flagged on their last call: "
                     + ", ".join(f"{r['account_name']} ({money(r['arr'])}, renews {r['renewal_date']:%b %-d})" for r in hidden[:3]))
    lines.append(f"<{url}|Full findings with quotes>")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the message, don't post it")
    args = ap.parse_args()
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row, connect_timeout=15) as conn:
        convs = conn.execute("select * from v_conversation_insights").fetchall()
        comp = conn.execute("select * from v_competitor_outcomes order by lost desc").fetchall()
        risk = conn.execute("select * from v_churn_risk_accounts").fetchall()
    if not convs:
        print("No extracted conversations yet; nothing to post.")
        return
    text = render(convs, comp, risk)
    print(text)
    if args.dry_run or not has_env("SLACK_WEBHOOK_URL"):
        print("\n(Slack skipped)")
        return
    r = requests.post(require_env("SLACK_WEBHOOK_URL"), json={"text": text}, timeout=15)
    print(f"\nSlack: {r.status_code}")
    r.raise_for_status()


if __name__ == "__main__":
    main()
