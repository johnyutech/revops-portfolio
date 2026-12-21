"""Account signals: which customers to call now, why, and how far ahead the same rules would have warned.

Rules: docs/account-signals/RULES.md (src/intel/rules.py). Reads Supabase only, unless --hubspot is given.

Usage:
    python src/account_signals.py                       # write analysis/account_signals/RESULTS.md
    python src/account_signals.py --hubspot --dry-run   # print the HubSpot plan, write nothing
    python src/account_signals.py --hubspot             # write three company properties (run locally, not in CI)
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

import psycopg
from psycopg.rows import dict_row

from config import AS_OF, ROOT, require_env
from intel.rules import (CALL_EXPANSION, CALL_RISK, LABEL, NONE, RENEWAL_DAYS, VERDICTS, WATCH, Talk, Verdict,
                         newly_called, next_renewal, rank, score)

OUT = ROOT / "analysis" / "account_signals" / "RESULTS.md"
HORIZON = 120                       # backtest: did the account churn within this many days?
PLANTED_TOLD_US = ["acc_0127", "acc_0140", "acc_0248", "acc_0298", "acc_0404"]   # ANSWER_KEY.md, hidden risk
ANGRY_FIXED = ["conv_c004", "conv_c032", "conv_c037"]


def month_end(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


# --------------------------------------------------------------------------- data
class Data:
    def __init__(self, conn):
        self.accounts = {r["id"]: r for r in conn.execute(
            """select a.id, a.name, a.status, a.arr, a.contract_start, a.renewal_date, a.churn_date, t.full_name as csm
               from accounts a left join team_members t on t.id = a.csm_id where a.status in ('active', 'churned')""")}
        self.health = {(r["account_id"], r["month"]): r for r in conn.execute("select * from account_health")}
        self.talks: dict[str, list[Talk]] = defaultdict(list)
        for r in conn.execute("""select conversation_id, account_id, occurred_at, churn_risk, confidence, insight
                                 from v_conversation_insights where kind <> 'sales_call'"""):
            i = r["insight"]
            self.talks[r["account_id"]].append(Talk(
                r["conversation_id"], r["occurred_at"], r["churn_risk"], tuple(i.get("risk_signals") or ()),
                bool(i.get("expansion_signal")), float(r["confidence"]), i.get("churn_risk_reason")))

    def active_on(self, d: date) -> list[str]:
        return [k for k, a in self.accounts.items()
                if a["contract_start"] and a["contract_start"] <= d and (a["churn_date"] is None or a["churn_date"] > d)]

    def score_at(self, d: date, ids: list[str] | None = None) -> list[Verdict]:
        out = []
        for k in ids if ids is not None else self.active_on(d):
            a = self.accounts[k]
            renew = a["renewal_date"] if d == AS_OF and a["status"] == "active" else next_renewal(a["contract_start"], d)
            out.append(score(k, self.health.get((k, d.replace(day=1))), self.talks.get(k, []), (renew - d).days, d))
        return out


# --------------------------------------------------------------------------- backtest
def backtest(data: Data) -> dict:
    """Score every month-end that has a usage trend and 120 days of outcomes after it."""
    first = min(m for (_, m), h in data.health.items() if h["usage_trend"] is not None)
    ends, d = [], month_end(first)
    while d <= AS_OF - timedelta(days=HORIZON):
        ends.append(d)
        d = month_end(d + timedelta(days=1))
    rows = []      # (date, account, verdict, red, churned within HORIZON)
    for d in ends:
        for v in data.score_at(d):
            churn = data.accounts[v.account_id]["churn_date"]
            h = data.health.get((v.account_id, d.replace(day=1)))
            rows.append((d, v.account_id, v, bool(h and h["band"] == "red"),
                         churn is not None and d < churn <= d + timedelta(days=HORIZON)))
    # each churn that had at least one scored month-end in the 120 days before it
    churns = {k: a["churn_date"] for k, a in data.accounts.items()
              if a["churn_date"] and any(c - timedelta(days=HORIZON) <= c2 < c for c in [a["churn_date"]] for c2 in ends)}

    def warned(test):
        lead, types = {}, Counter()
        for k, c in churns.items():
            hits = sorted((d, v) for d, kk, v, red, _ in rows if kk == k and c - timedelta(days=HORIZON) <= d < c
                          and test(v, red))
            if hits:
                lead[k] = (c - hits[0][0]).days
                types.update(list(hits[0][1].fired))
        return lead, types

    def hit_rate(test):
        flagged = [r for r in rows if test(r[2], r[3])]
        return len(flagged), sum(r[4] for r in flagged)

    call = lambda v, red: v.verdict == CALL_RISK            # noqa: E731
    red_only = lambda v, red: red                            # noqa: E731
    told = lambda v, red: "told_us" in v.fired               # noqa: E731
    false = Counter(" + ".join(sorted(v.fired)) for _, _, v, _, churned in rows if v.verdict == CALL_RISK and not churned)
    return {"false": false, "ends": ends, "rows": len(rows), "churned_rows": sum(r[4] for r in rows), "churns": churns,
            "call": (warned(call), hit_rate(call)), "red": (warned(red_only), hit_rate(red_only)),
            "told": (warned(told), hit_rate(told))}


# --------------------------------------------------------------------------- report
def usd(v) -> str:
    v = float(v)
    return f"${v / 1e6:.2f}M" if v >= 1e6 else f"${int(v / 1e3 + 0.5)}k"


def pct(a, b) -> str:
    return f"{a / b:.0%}" if b else "n/a"


def render(data: Data, now: list[Verdict], before: list[Verdict], bt: dict) -> str:
    acc = data.accounts
    arr = {k: float(a["arr"]) for k, a in acc.items()}
    ranks = rank(now, arr)
    by = defaultdict(list)
    for v in now:
        by[v.verdict].append(v)
    red = {k for k in acc if (h := data.health.get((k, AS_OF.replace(day=1)))) and h["band"] == "red"}
    call = by[CALL_RISK] + by[CALL_EXPANSION]
    not_red = [v for v in by[CALL_RISK] if v.account_id not in red]
    new = newly_called(now, before)
    told = [v for v in now if v.account_id in PLANTED_TOLD_US]
    angry = {t.conversation_id: k for k, ts in data.talks.items() for t in ts if t.conversation_id in ANGRY_FIXED}
    v_by = {v.account_id: v for v in now}
    no_talk = sum(v.no_recent_talk for v in now)

    L = ["# Account signals: results", "",
         f"> **Synthetic data.** As of {AS_OF:%B %-d, %Y}. Written by `python src/account_signals.py`. "
         "Rules: [RULES.md](../../docs/account-signals/RULES.md), committed before the first run.", "",
         f"**{len(call)} of {len(now)} active customers to call now ({usd(sum(arr[v.account_id] for v in call))} ARR):** "
         f"{len(by[CALL_RISK])} for risk, {len(by[CALL_EXPANSION])} for expansion. {len(by[WATCH])} more to watch. "
         f"{len(not_red)} of the risk calls are accounts the health score doesn't show as red.", "",
         f"**{no_talk} of {len(now)} accounts ({pct(no_talk, len(now))}) have no conversation in the last 45 days**, "
         "so for them only usage and support can fire. Missing calls are listed, not treated as safe.", "",
         "| Verdict | Accounts | ARR |", "|---|---|---|"]
    for k in VERDICTS:
        L.append(f"| {LABEL[k]} | {len(by[k])} | {usd(sum(arr[v.account_id] for v in by[k])) if by[k] else '$0'} |")
    L += ["", f"**New since {month_end(AS_OF.replace(day=1) - timedelta(days=1)):%b %-d}:** "
          + (", ".join(acc[v.account_id]["name"] for v in new) if new else "none"), "",
          "## Who to call", "", "Ranked: ARR per day until renewal, the renewal list's own order.", "",
          "| # | Account | ARR | Renews | CSM | Verdict | Why |", "|---|---|---|---|---|---|---|"]
    for v in sorted(call, key=lambda v: ranks[v.account_id]):
        a = acc[v.account_id]
        L.append(f"| {ranks[v.account_id]} | {a['name']} | {usd(a['arr'])} | {a['renewal_date']:%b %-d, %Y} | "
                 f"{a['csm'] or 'unassigned'} | {LABEL[v.verdict]} | {v.reason()} |")

    (lead, types), (n_flag, n_hit) = bt["call"]
    (rlead, _), (r_flag, r_hit) = bt["red"]
    (tlead, _), (t_flag, t_hit) = bt["told"]
    n_churn = len(bt["churns"])
    only_told = sorted(set(lead) - set(rlead))
    L += ["", "## Backtest: would it have warned us?", "",
          f"I scored every account at each of {len(bt['ends'])} month-ends, {bt['ends'][0]:%b %Y} to "
          f"{bt['ends'][-1]:%b %Y}, using only what was known on that date. Then I checked who churned in the next "
          f"{HORIZON} days. {n_churn} churns fall in that window.", "",
          "| Rule | Churns warned ahead | Median warning | Flagged account-months that churned within 120 days |",
          "|---|---|---|---|",
          f"| **Call now: risk** | {len(lead)} of {n_churn} | {median(lead.values()) if lead else 0:.0f} days | "
          f"{n_hit} of {n_flag} ({pct(n_hit, n_flag)}) |",
          f"| Health score red alone | {len(rlead)} of {n_churn} | {median(rlead.values()) if rlead else 0:.0f} days | "
          f"{r_hit} of {r_flag} ({pct(r_hit, r_flag)}) |",
          f"| Customer told us alone | {len(tlead)} of {n_churn} | {median(tlead.values()) if tlead else 0:.0f} days | "
          f"{t_hit} of {t_flag} ({pct(t_hit, t_flag)}) |",
          f"| Any account, any month | | | {bt['churned_rows']} of {bt['rows']} "
          f"({pct(bt['churned_rows'], bt['rows'])}) |", "",
          f"- **What fired first** for the churns it warned about: "
          + ", ".join(f"{k.replace('_', ' ')} {n}" for k, n in types.most_common()) + ".",
          f"- **False alarms:** {n_flag - n_hit} flagged account-months didn't churn within 120 days. By what fired: "
          + ", ".join(f"{k.replace('_', ' ')} {n}" for k, n in bt["false"].most_common()) + ". Support tickets alone, "
          "near a renewal, are the noisy part of the rule. I haven't changed it, because the rules were fixed before "
          "the first run.",
          f"- **Churns warned by these rules but not by a red score:** {len(only_told)}"
          + (f" ({', '.join(acc[k]['name'] for k in only_told)})" if only_told else "") + ".",
          "- **Why the numbers look this good:** the simulation gives nearly every lost customer the same usage decline "
          "60 to 90 days before it leaves, and the planted calls happen in the same window. This shows the rules and "
          "the backtest work, not that they would do this well on real customers.", "",
          "## Checks against the planted answers", "",
          "These can't fail on merit: the same plan made the data and these accounts. They check the plumbing.", "",
          f"- Risk only in a conversation, Call now: risk: **{sum(v.verdict == CALL_RISK for v in told)} of "
          f"{len(PLANTED_TOLD_US)}**"
          + "".join(f"\n  - {acc[v.account_id]['name']}: {LABEL[v.verdict]}" for v in told if v.verdict != CALL_RISK),
          f"- Angry customers whose problem was fixed, not Call now from the conversation: **"
          f"{sum('told_us' not in v_by[k].fired for k in angry.values() if k in v_by)} of {len(angry)}**",
          f"- Planted declining accounts (red today) with Usage firing: **"
          f"{sum('usage' in v_by[k].fired for k in red if k in v_by)} of {len(red & set(v_by))}**", ""]
    return "\n".join(L)


# --------------------------------------------------------------------------- HubSpot
PROPS = {
    "rl_signal_verdict": ("Signals: verdict", "enumeration", "select", VERDICTS),
    "rl_signal_rank": ("Signals: call order (1 = first)", "number", "number", None),
    "rl_signal_reason": ("Signals: why, with dates", "string", "textarea", None),
}
GROUP = ("rl_account_signals", "Account signals")


def hubspot(data: Data, now: list[Verdict], dry: bool) -> None:
    from conversations.writeback import RecordPlan
    from crm_writeback import write_properties
    from hubspot import HubSpot, HubSpotError

    hs = HubSpot(require_env("HUBSPOT_TOKEN"))
    existing = {p["name"] for p in hs.request("GET", "/crm/v3/properties/companies")["results"]}
    if not dry:
        try:
            hs.request("POST", "/crm/v3/properties/companies/groups", json={"name": GROUP[0], "label": GROUP[1]})
        except HubSpotError as e:
            if "409" not in str(e) and "already exists" not in str(e).lower():
                raise
        for name, (label, type_, field, options) in PROPS.items():
            if name in existing:
                continue
            body = {"name": name, "label": label, "type": type_, "fieldType": field, "groupName": GROUP[0],
                    "description": "Written by the account-signals rules (no AI). Edit it and the job won't overwrite it."}
            if options:
                body["options"] = [{"label": LABEL[o], "value": o, "displayOrder": k} for k, o in enumerate(options)]
            hs.request("POST", "/crm/v3/properties/companies", json=body)
            print(f"  created companies.{name}")
    ranks = rank(now, {k: float(a["arr"]) for k, a in data.accounts.items()})
    plans = [RecordPlan("companies", v.account_id, "", {"rl_signal_verdict": v.verdict,
                                                        "rl_signal_rank": str(ranks.get(v.account_id, "")),
                                                        "rl_signal_reason": v.reason()}) for v in now]
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row, connect_timeout=15) as conn:
        stats = write_properties(hs, conn, plans, {"deals": set(), "companies": set(PROPS)}, dry)
    print(("DRY RUN, nothing written. " if dry else "") + "HubSpot: " + "; ".join(f"{k}: {v}" for k, v in stats.items()))


def load(conn) -> tuple[Data, list[Verdict], list[Verdict]]:
    data = Data(conn)
    ids = [k for k, a in data.accounts.items() if a["status"] == "active"]
    prev = month_end(AS_OF.replace(day=1) - timedelta(days=1))
    return data, data.score_at(AS_OF, ids), data.score_at(prev)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--hubspot", action="store_true", help="write the verdicts to HubSpot company properties")
    ap.add_argument("--dry-run", action="store_true", help="with --hubspot: print the plan, write nothing")
    args = ap.parse_args()
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        conn.read_only = True
        data, now, before = load(conn)
        bt = None if args.hubspot else backtest(data)
    if args.hubspot:
        hubspot(data, now, args.dry_run)
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(data, now, before, bt))
    c = Counter(v.verdict for v in now)
    print(f"Wrote {OUT.relative_to(ROOT)}: " + ", ".join(f"{LABEL[k]} {c[k]}" for k in VERDICTS))


if __name__ == "__main__":
    main()
