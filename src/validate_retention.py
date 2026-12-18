"""Re-run the retention queries and check them against sources that could disagree.

  1. Every saved query runs and returns rows
  2. Waterfall: start + movements = end in every quarter, each end is the next start, and quarter-end ARR and
     customer counts match an independent rebuild from the raw tables (gtm_metrics.Account, no retention views)
  3. Tie-outs: per-account ARR vs the accounts table, churn vs churn dates, GRR/NRR vs the published dashboard
  4. Cuts and cohorts: every dimension adds up to the total, annual contracts hold 100% before month 12
  5. ANSWER_KEY.md: churned accounts, sliding accounts and conversation-only risk all match what was planted
  6. Documents: the headline numbers in MEMO.md and EXEC_QUESTIONS.md are the ones the database gives today, and
     RENEWALS.md is exactly what the data and the plan file produce
  7. Renewal list: nobody who should be on it is missing, and the dashboard shows the same list

--live skips 5 and 6, which grade the demo: they expect the planted accounts and the November memo, so they would fail
the first time a real customer left. The weekly job uses --live; run everything before publishing the documents.

Read-only. Exit code 1 if any check fails.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date, timedelta

import psycopg
from psycopg.rows import dict_row

from config import AS_OF, ROOT, require_env
from gtm_metrics import Account, trailing_retention
from renewals import OUT as RENEWALS_MD, load_forecast, load_list, render
from run_retention import QUERY_DIR, query_files

RESULTS: list[bool] = []
KEY = (ROOT / "ANSWER_KEY.md").read_text()
CENT = 0.05          # sums of rounded cents; the rebuild is unrounded, so it gets $1 across ~250 accounts


def section(title):
    print(f"\n{title}\n{'-' * len(title)}")


def check(ok, label, detail=""):
    RESULTS.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail else ""))


def load_accounts(conn) -> dict[str, Account]:
    accts = {r["id"]: Account(r["id"], r["segment"], r["status"], float(r["arr"]), r["contract_start"], r["renewal_date"],
                              r["churn_date"])
             for r in conn.execute("select * from accounts where status in ('active', 'churned')")}
    for r in conn.execute("select account_id, month, seats_purchased from product_usage_monthly"):
        if r["account_id"] in accts:
            accts[r["account_id"]].seats[r["month"]] = r["seats_purchased"]
    return accts


def waterfall(conn, accts, live=False):
    section("2. Waterfall reconciliation by quarter")
    rows = conn.execute("select * from v_arr_waterfall_quarterly order by quarter_start").fetchall()
    starts = {r["quarter"]: r["start_customers"] for r in conn.execute("select * from v_retention_quarterly")}
    prev = None
    print(f"      {'quarter':<9}{'start':>12}{'new':>11}{'expansion':>11}{'contraction':>12}{'churn':>11}{'end':>12}"
          f"{'rebuilt':>12}")
    for r in rows:
        v = {k: float(r[k]) for k in ("start_arr", "new_arr", "expansion_arr", "contraction_arr", "churn_arr", "end_arr")}
        q_end = min(date(r["quarter_start"].year + (r["quarter_start"].month == 10), (r["quarter_start"].month + 2) % 12 + 1, 1)
                    - timedelta(days=1), AS_OF)
        live = [a for a in accts.values() if a.contract_start <= q_end and (a.churn is None or a.churn > q_end)]
        # Seats on the next day's monthly row include every change made in the quarter, and also a renewal that falls
        # exactly on that day, which belongs to the next quarter: step back for those.
        nxt = q_end + timedelta(days=1)
        same_day = lambda a: (a.contract_start.month, a.contract_start.day) == (nxt.month, nxt.day)  # noqa: E731
        rebuilt = sum(a.arr_at(q_end if same_day(a) else nxt) for a in live)
        sums = abs(v["start_arr"] + v["new_arr"] + v["expansion_arr"] + v["contraction_arr"] + v["churn_arr"] - v["end_arr"]) < CENT
        chained = prev is None or abs(prev["end"] - v["start_arr"]) < CENT
        n_ok = prev is None or starts[r["quarter"]] == prev["n"]
        print(f"      {r['quarter']:<9}{v['start_arr']:>12,.0f}{v['new_arr']:>11,.0f}{v['expansion_arr']:>11,.0f}"
              f"{v['contraction_arr']:>12,.0f}{v['churn_arr']:>11,.0f}{v['end_arr']:>12,.0f}{rebuilt:>12,.0f}"
              + ("  partial" if r["is_partial"] else ""))
        check(sums and chained and n_ok and abs(rebuilt - v["end_arr"]) < 1,
              f"{r['quarter']}: adds up, starts where the last quarter ended, matches the independent rebuild",
              f"{len(live)} customers at quarter end")
        prev = {"end": v["end_arr"], "n": len(live)}
    check(live or len(rows) == 8 + 1, f"all {len(rows)} quarters covered", f"{rows[0]['quarter']} to {rows[-1]['quarter']}")
    return rows


def tie_outs(conn, accts, rows):
    section("3. Tie-outs to other sources")
    net = {r["account_id"]: float(r["arr"]) for r in
           conn.execute("select account_id, sum(arr_delta) as arr from arr_movements group by 1")}
    off = [a.id for a in accts.values() if abs(net.get(a.id, -1) - (a.arr if a.status == "active" else 0)) > 0.01]
    check(not off and len(net) == len(accts), "every account's movements end at its ARR in the accounts table (0 if churned)",
          f"{len(net) - len(off)}/{len(accts)}")
    active = sum(a.arr for a in accts.values() if a.status == "active")
    check(abs(float(rows[-1]["end_arr"]) - active) < CENT, f"ending ARR ${active:,.0f} = active ARR in the accounts table")
    churned = [a for a in accts.values() if a.churn]
    check(sum(r["churned_customers"] for r in rows) == len(churned)
          and abs(sum(float(r["churn_arr"]) for r in rows) + sum(a.arr for a in churned)) < CENT,
          "churned customers and ARR match the accounts table", f"{len(churned)} customers")

    ttm = conn.execute("select * from v_retention_ttm where dimension = 'All'").fetchone()
    py = trailing_retention(list(accts.values()), AS_OF)
    html = (ROOT / "docs" / "dashboard" / "index.html").read_text()
    page = json.loads(re.search(r"const D = (\{.*?\});\n", html, re.S).group(1))["metrics"]["All"]["retention"]
    for name, sql, key in (("GRR", ttm["grr"], "grr"), ("NRR", ttm["nrr"], "nrr_seat_proxy")):
        check(abs(float(sql) - page[key]) < 1e-4 and abs(float(sql) - py[key]) < 1e-4,
              f"12-month {name} {float(sql):.1%} = the published dashboard", f"page {page[key]:.4f}, SQL {sql}")
    check((ttm["start_customers"], ttm["churned_customers"]) == (page["cohort"], page["churned"]),
          "same cohort as the dashboard", f"{ttm['churned_customers']} of {ttm['start_customers']} churned")
    return ttm


def cuts_and_cohorts(conn, ttm):
    section("4. Cuts and cohorts")
    agg = defaultdict(lambda: [0, 0.0, 0.0])
    for r in conn.execute("select * from v_retention_ttm"):
        t = agg[r["dimension"]]
        t[0] += r["start_customers"]; t[1] += float(r["start_arr"]); t[2] += float(r["end_arr"])
    want = agg.pop("All")
    bad = [d for d, t in agg.items() if t[0] != want[0] or abs(t[1] - want[1]) > CENT or abs(t[2] - want[2]) > CENT]
    check(not bad and len(agg) == 4, "segment, tier, lead source and CSM each add up to the total", ", ".join(sorted(agg)))
    co = conn.execute("select * from v_retention_cohort order by cohort, months").fetchall()
    check(all(float(r["gross_retention"]) == 1 for r in co if r["months"] < 12), "cohorts hold 100% before month 12 (annual contracts)")
    last, ok = {}, True
    for r in co:
        g = float(r["gross_retention"])
        if r["is_complete"]:
            ok &= g <= last.get(r["cohort"], 1.0) + 1e-9
            last[r["cohort"]] = g
    check(ok, "gross cohort retention never rises")


def answer_key(conn, accts, ttm):
    section("5. ANSWER_KEY.md")
    ids = lambda text: set(re.findall(r"`(acc_\d+)`", text))  # noqa: E731
    planted = ids(KEY.split("**50 churned accounts:**")[1].split("\n")[0])
    found = {r["account_id"] for r in conn.execute("select account_id from arr_movements where movement_type = 'churn'")}
    check(found == planted, "churn movements are exactly the 50 planted churned accounts", f"{len(found & planted)}/50")
    actions = conn.execute((QUERY_DIR / "08_renewal_list.sql").read_text()).fetchall()
    actions = [r for r in actions if r["why_listed"] != "size only"]
    red = {r["account_id"] for r in actions if r["why_listed"] == "red score"}
    sliding = ids(KEY.split("10 active accounts are already sliding")[1].split("\n")[0])
    check(red == sliding, "red accounts on the renewal list are the 10 planted sliding accounts", f"{len(red & sliding)}/10")
    hidden = ids(KEY.split("### 4. Risk the health score can't see")[1].split("**Angry but not at risk**")[0])
    talk = {r["account_id"] for r in actions if r["why_listed"] == "customer told us"}
    check(talk == hidden, "conversation-only accounts are the 5 planted ones", f"{len(talk & hidden)}/5")
    return actions


def documents(conn, ttm, actions):
    section("6. Numbers quoted in the documents")
    lost = conn.execute((QUERY_DIR / "exec" / "q07_concentration.sql").read_text()).fetchall()
    lead = conn.execute((QUERY_DIR / "exec" / "q03_health_lead_time.sql").read_text()).fetchone()
    big = conn.execute((QUERY_DIR / "09_large_renewals.sql").read_text()).fetchall()
    seg = {r["value"]: r for r in conn.execute("select * from v_retention_ttm where dimension = 'Segment'")}
    size = conn.execute((QUERY_DIR / "10_loss_by_size.sql").read_text()).fetchall()
    year = conn.execute((QUERY_DIR / "13_year_over_year.sql").read_text()).fetchall()
    fc, queue = load_forecast(conn), load_list(conn)
    risk = sum(float(r["arr"]) for r in actions)
    big_risk = [r for r in actions if float(r["arr"]) >= 250000]
    past = [r for r in big if r["period"] == "last 12 months"]
    ahead = [r for r in big if r["period"] == "next 120 days"]
    m = lambda v: f"${float(v) / 1e6:.2f}M"  # noqa: E731
    k = lambda v: f"${float(v) / 1e3:.0f}k"  # noqa: E731
    p = lambda v: f"{100 * float(v):.1f}%"  # noqa: E731
    nrr = lambda r: p(r["end_arr"] / r["start_arr"])  # noqa: E731  (from dollars: the view's nrr is already rounded)
    both = {"12-month churned ARR": m(-ttm["churn_arr"]), "GRR": p(ttm["grr"]), "NRR": nrr(ttm),
            "share from the top 3 losses": f"{float(lost[2]['running_share']):.0%}",
            "GRR without the top 3 losses": p(lost[2]["grr_had_we_kept_these"]),
            "ARR on the action list": m(risk), "$250k+ ARR on the action list": m(sum(float(r["arr"]) for r in big_risk)),
            "median warning days": f"{lead['median_lead_days']:.0f} days",
            "$250k+ renewals lost": f"{sum(r['lost'] for r in past)} of {sum(r['renewals'] for r in past)}",
            "$250k+ ARR renewing in 120 days": m(sum(float(r["arr_up"]) for r in ahead))}
    per_segment = {f"{s} NRR": nrr(r) for s, r in seg.items()} | {f"{s} churned ARR": k(-r["churn_arr"]) for s, r in seg.items()}
    memo_only = {"GRR the year before": f"{year[0]['grr_pct']}%", "$250k+ share of ARR": f"{size[0]['pct_of_start_arr']:.0f}%",
                 "$250k+ share of losses": f"{size[0]['pct_of_arr_lost']:.0f}%",
                 **{f"{r['size_band']} loss rate": f"{r['pct_of_band_arr_lost']}%" for r in size},
                 "renewal list ARR": m(sum(r["arr"] for r in queue)), "forecast": m(fc["Total"]["my_call"]),
                 "forecast low": m(fc["Total"]["low_case"]), "forecast high": m(fc["Total"]["high_case"])}
    back = conn.execute((QUERY_DIR / "12_forecast_backtest.sql").read_text()).fetchall()
    check(RENEWALS_MD.exists() and RENEWALS_MD.read_text() == render(queue, fc, back),
          "RENEWALS.md is what the data and the plan file produce today")
    check(abs(float(year[1]["grr_pct"]) - 100 * float(ttm["grr"])) < 0.06, "year-over-year query agrees with the 12-month GRR",
          f"{year[1]['grr_pct']}%")
    for name, want in (("MEMO.md", both | per_segment | memo_only), ("EXEC_QUESTIONS.md", both | per_segment)):
        path = QUERY_DIR / name
        text = path.read_text() if path.exists() else ""
        missing = [f"{label} {v}" for label, v in want.items() if v not in text]
        check(not missing, f"{name} quotes all {len(want)} headline numbers as the database gives them",
              "missing: " + "; ".join(missing) if missing else "")


def renewal_list(conn):
    section("7. Renewal list")
    queue = load_list(conn)
    on = {r["account_id"] for r in queue}
    # Rebuilt from the raw tables, without the view.
    want = {r["id"] for r in conn.execute("""
        select a.id from accounts a
        join account_health h on h.account_id = a.id and h.month = (select max(month) from account_health)
        where a.status = 'active' and a.renewal_date > %(d)s and ((a.arr >= 250000 and a.renewal_date <= %(d)s::date + 120)
            or (h.band = 'red' and a.renewal_date <= %(d)s::date + 180))""", {"d": AS_OF})}
    check(want <= on, "every red account and every $250k+ renewal due in 120 days is on the list",
          f"{len(want)} required, {len(on)} listed" + (f"; missing {sorted(want - on)}" if want - on else ""))
    html = (ROOT / "docs" / "dashboard" / "index.html").read_text()
    page = json.loads(re.search(r"const D = (\{.*?\});\n", html, re.S).group(1))["queue"]
    check([(q["name"], q["next"]) for q in page] == [(r["account_name"], r["next_step"]) for r in queue],
          "the dashboard shows the same accounts, order and next steps", f"{len(page)} accounts")
    total = load_forecast(conn)["Total"]
    up = conn.execute("""select count(*) as n, sum(arr) as arr from accounts where status = 'active'
        and renewal_date > %(d)s and renewal_date <= %(d)s::date + 120""", {"d": AS_OF}).fetchone()
    check((total["renewals"], float(total["arr_up"])) == (up["n"], float(up["arr"])) and
          total["low_case"] <= total["my_call"] <= total["high_case"],
          "the forecast covers every renewal due in 120 days", f"{up['n']} renewals, ${float(up['arr']):,.0f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--live", action="store_true", help="only checks that hold on live data (skip the answer key and documents)")
    live = ap.parse_args().live
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        conn.read_only = True
        section("1. Saved queries")
        empty = [f.name for f in query_files() if not conn.execute(f.read_text()).fetchall()]
        check(live or not empty, f"all {len(query_files())} queries run" + ("" if live else " and return rows"), ", ".join(empty))
        accts = load_accounts(conn)
        rows = waterfall(conn, accts, live)
        ttm = tie_outs(conn, accts, rows)
        cuts_and_cohorts(conn, ttm)
        if not live:
            documents(conn, ttm, answer_key(conn, accts, ttm))
        renewal_list(conn)
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} checks passed")
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
