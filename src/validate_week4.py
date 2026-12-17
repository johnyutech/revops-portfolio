"""Check the Week 4 analytics layer against ANSWER_KEY.md.

  1. Pipeline: the v_deal_facts view reproduces every planted pattern (partner, segment, reps, Q4 seasonality)
  2. Health score: the 10 sliding accounts are red, few false alarms, every active account scored
  3. Backtest: churned accounts were red before they left, and how early

Exit code 1 if any check fails.
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from statistics import median

import psycopg
from psycopg.rows import dict_row

from config import ROOT, require_env
from health.score import add_months

RESULTS: list[bool] = []
KEY = (ROOT / "ANSWER_KEY.md").read_text()


def section(title):
    print(f"\n{title}\n{'-' * len(title)}")


def check(ok, label, detail=""):
    RESULTS.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail else ""))


def win_rate(deals):
    closed = [d for d in deals if d["is_closed"]]
    return sum(d["is_won"] for d in closed), len(closed)


def pct(n, d):
    return f"{100 * n / d:.0f}%" if d else "n/a"


def pipeline(deals):
    section("1. Pipeline patterns (v_deal_facts vs ANSWER_KEY.md)")
    m = re.search(r"\| Partner \| (\d+) \| (\d+)% \| (\d+) \|\n\| All other sources \| (\d+) \| (\d+)% \| (\d+) \|", KEY)
    for label, ds, (n, rate, days) in (
            ("Partner", [d for d in deals if d["source"] == "Partner"], m.group(1, 2, 3)),
            ("other sources", [d for d in deals if d["source"] != "Partner"], m.group(4, 5, 6))):
        w, c = win_rate(ds)
        cyc = int(median(d["cycle_days"] for d in ds if d["is_won"]))
        check(c == int(n) and pct(w, c) == f"{rate}%" and cyc == int(days),
              f"{label}: win rate {pct(w, c)} of {c} closed, median {cyc} days to win",
              f"key: {rate}% of {n}, {days} days")

    for seg, n, avg, days in re.findall(r"\| (SMB|Mid-Market|Enterprise) \| (\d+) \| \$([\d,]+) \| (\d+) days \|", KEY):
        won = [d for d in deals if d["segment"] == seg and d["is_won"]]
        a = sum(float(d["amount"]) for d in won) / len(won)
        cyc = int(median(d["cycle_days"] for d in won))
        check(len(won) == int(n) and f"{a:,.0f}" == avg and cyc == int(days),
              f"{seg}: {len(won)} won, avg ${a:,.0f}, median {cyc} days", f"key: {n}, ${avg}, {days} days")

    by_rep = defaultdict(list)
    for d in deals:
        by_rep[d["owner_id"]].append(d)
    rows = re.findall(r"\| [^|(]+\((tm_\d+)\)[^|]*\| [^|]+ \| (\d+)/(\d+) = \d+% \| (\d+)% \|", KEY)
    ok = all(win_rate(by_rep[rep]) == (int(w), int(c)) for rep, w, c, _ in rows)
    check(ok and len(rows) == 8, "every rep's win rate matches the key", f"{len(rows)} reps")
    star = re.search(r"\((tm_\d+)\) \*\*\(planted: strong\)", KEY).group(1)
    weak = re.search(r"\((tm_\d+)\) \*\*\(planted: weak\)", KEY).group(1)
    gaps = {}
    for rep, ds in by_rep.items():
        w, c = win_rate(ds)
        sw, sc = win_rate([d for d in deals if d["segment"] == ds[0]["segment"]])
        gaps[rep] = w / c - sw / sc
    check(max(gaps, key=gaps.get) == star and min(gaps, key=gaps.get) == weak,
          "the planted strong and weak reps are the extremes vs their own segment",
          f"{star} {gaps[star]:+.0%}, {weak} {gaps[weak]:+.0%}")

    q = defaultdict(float)
    for d in deals:
        if d["is_won"] and d["close_year"] == 2025:
            q[d["close_quarter"]] += float(d["amount"] or 0)
    line = " · ".join(f"Q{k}: ${q[k] / 1e6:.2f}M ({pct(q[k], sum(q.values()))})" for k in range(1, 5))
    check(line in KEY and q[4] == max(q.values()), "2025 bookings by quarter match the key, Q4 highest", line)


def health(conn):
    section("2. Health score (v_account_health)")
    at_risk = re.findall(r"`(acc_\d+)`", KEY.split("10 active accounts are already sliding")[1].split("\n")[0])
    latest = {r["account_id"]: r for r in conn.execute("select * from v_account_health")}
    active = [r["id"] for r in conn.execute("select id from accounts where status = 'active'")]
    check(len(latest) == len(active) and {r["month"] for r in latest.values()} == {max(r["month"] for r in latest.values())},
          "every active account has a score for the latest month", f"{len(latest)}/{len(active)}")
    red = {a for a, r in latest.items() if r["band"] == "red"}
    caught = [a for a in at_risk if a in red]
    check(len(at_risk) == 10 and len(caught) == 10, "sliding accounts flagged red", f"{len(caught)}/{len(at_risk)}")
    false_red = red - set(at_risk)
    check(len(false_red) <= 0.05 * (len(active) - len(at_risk)), "false alarms: healthy accounts flagged red ≤ 5%",
          f"{len(false_red)} of {len(active) - len(at_risk)}")
    yellow = [a for a, r in latest.items() if r["band"] == "yellow"]
    print(f"      yellow (watch list, not scored as alarms): {len(yellow)} {sorted(yellow)}")
    for a in at_risk:
        r = latest[a]
        print(f"      {a} {r['account_name'][:30]:<30} score {r['score']:>3}  renews {r['renewal_date']}  {r['reason']}")


def backtest(conn):
    section("3. Backtest on churned accounts")
    churned = re.findall(r"`(acc_\d+)`", KEY.split("**50 churned accounts:**")[1].split("\n")[0])
    dates = dict(conn.execute("select id, churn_date from accounts where status = 'churned'"))
    scores = defaultdict(dict)
    for a, month, band in conn.execute(
            "select account_id, month, band from account_health where account_id = any(%s)", (churned,)):
        scores[a][month] = band
    red_last, lead = 0, []
    for a in churned:
        churn_month = dates[a].replace(day=1)
        before = [add_months(churn_month, -k) for k in (1, 2, 3)]   # last 3 full months before churn
        if scores[a].get(before[0]) == "red":
            red_last += 1
        k = 0
        while k < 3 and scores[a].get(before[k]) == "red":
            k += 1
        lead.append(k)
    check(len(churned) == 50 and red_last >= 0.9 * len(churned),
          "red in the last full month before churning ≥ 90%", f"{red_last}/{len(churned)}")
    early = sum(k >= 2 for k in lead)
    print(f"      red 2+ months before churn: {early}/{len(churned)} · "
          f"months of warning: {dict(sorted((k, lead.count(k)) for k in set(lead)))}")


def main():
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        deals = conn.execute("select * from v_deal_facts").fetchall()
        print(f"Checking {len(deals)} deals and the health score against ANSWER_KEY.md")
        pipeline(deals)
    with psycopg.connect(require_env("SUPABASE_DB_URL")) as conn:
        conn.row_factory = dict_row
        health(conn)
        conn.row_factory = psycopg.rows.tuple_row
        backtest(conn)
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} checks passed")
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
