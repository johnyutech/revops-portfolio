"""Check the Week 4 analytics layer against ANSWER_KEY.md.

  1. Pipeline: the v_deal_facts view reproduces every planted pattern (partner, segment, reps, Q4 seasonality)
  2. Health score: the 10 sliding accounts are red, few false alarms, every active account scored
  3. Backtest: churned accounts were red before they left, and how early
  4. Dashboard: the headline numbers on the published page, recomputed with plain SQL on the raw tables

--live runs only the checks that hold on live data: every active account is scored, and the page matches SQL (4). The
weekly job uses it. The rest grade the demo against what was planted, so a real new loss would fail them.

Exit code 1 if any check fails.
"""
from __future__ import annotations

import argparse
import json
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
        sw, sc = win_rate([d for d in deals if d["segment"] == ds[0]["segment"] and d["owner_id"] != rep])
        gaps[rep] = w / c - sw / sc
    check(max(gaps, key=gaps.get) == star and min(gaps, key=gaps.get) == weak,
          "the planted strong and weak reps are the extremes vs the rest of their segment",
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


DASH_SQL = {
    "active_arr": "select sum(arr) from accounts where status = 'active'",
    "red_arr": """select coalesce(sum(a.arr), 0) from accounts a
        join account_health h on h.account_id = a.id and h.month = (select max(month) from account_health)
        where a.status = 'active' and h.band = 'red'
          and a.renewal_date > %(as_of)s and a.renewal_date <= %(as_of)s::date + 120""",
    "open": "select sum(amount) from opportunities where not is_closed and amount is not null",
    "cleanup": """select sum(amount) from opportunities where not is_closed and amount is not null
        and (last_activity_date < %(as_of)s::date - 30 or close_date < %(as_of)s)""",
    # 12-month GRR: cohort under contract on 2025-12-01; ARR then = ARR now x seats then / seats now
    "grr": """with seats as (
          select a.id, a.arr, a.churn_date,
            coalesce((select seats_purchased from product_usage_monthly u where u.account_id = a.id and u.month <= %(start)s
                      order by month desc limit 1),
                     (select seats_purchased from product_usage_monthly u where u.account_id = a.id order by month limit 1)) as s0,
            (select seats_purchased from product_usage_monthly u where u.account_id = a.id order by month desc limit 1) as s1
          from accounts a
          where a.status in ('active', 'churned') and a.contract_start < %(start)s
            and (a.churn_date is null or a.churn_date >= %(start)s))
        select 1 - sum(arr * s0 / s1) filter (where churn_date <= %(as_of)s) / sum(arr * s0 / s1) from seats""",
}


def dashboard(conn):
    section("4. Published dashboard vs independent SQL")
    html = (ROOT / "docs" / "dashboard" / "index.html").read_text()
    data = json.loads(re.search(r"const D = (\{.*?\});\n", html, re.S).group(1))
    m = data["metrics"]["All"]
    params = {"as_of": data["asOf"], "start": m["retention"]["start"]}
    sql = {k: float(conn.execute(q, params).fetchone()[0]) for k, q in DASH_SQL.items()}
    page = {"active_arr": m["active_arr"], "red_arr": m["red_arr"], "open": m["open"], "cleanup": m["cleanup"],
            "grr": m["retention"]["grr"]}
    for k in DASH_SQL:
        tol = 1e-6 if k == "grr" else 0.5
        fmt = (lambda v: f"{v:.2%}") if k == "grr" else (lambda v: f"${v:,.0f}")
        check(abs(page[k] - sql[k]) <= tol, f"{k}: page {fmt(page[k])}", f"SQL {fmt(sql[k])}")
    segs = sum(data["metrics"][s]["red_arr"] for s in ("SMB", "Mid-Market", "Enterprise"))
    check(abs(segs - m["red_arr"]) < 0.5, "segment filters add up to the All view (red ARR)", f"${segs:,.0f}")


def every_account_scored(conn):
    section("2. Health score")
    n, scored, month, usage = conn.execute("""
        select count(*), count(h.account_id), (select max(month) from account_health), (select max(month) from product_usage_monthly)
        from accounts a left join account_health h on h.account_id = a.id and h.month = (select max(month) from account_health)
        where a.status = 'active'""").fetchone()
    check(scored == n and n > 0, "every active account has a score for the latest month", f"{scored}/{n}")
    check(month == usage, "scores use the latest usage month", f"{month}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--live", action="store_true", help="only checks that hold on live data (skip the answer key)")
    if ap.parse_args().live:
        with psycopg.connect(require_env("SUPABASE_DB_URL")) as conn:
            every_account_scored(conn)
            dashboard(conn)
        finish()
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        deals = conn.execute("select * from v_deal_facts").fetchall()
        print(f"Checking {len(deals)} deals and the health score against ANSWER_KEY.md")
        pipeline(deals)
    with psycopg.connect(require_env("SUPABASE_DB_URL")) as conn:
        conn.row_factory = dict_row
        health(conn)
        conn.row_factory = psycopg.rows.tuple_row
        backtest(conn)
        dashboard(conn)
    finish()


def finish():
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} checks passed")
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
