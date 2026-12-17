"""Validate the dataset: row counts, foreign keys, planted patterns, planted mess, HubSpot sync.

Usage:
    python src/validate.py               # reads Supabase if SUPABASE_DB_URL is set, else data/*.csv
    python src/validate.py --source csv  # force the CSV files
    python src/validate.py --no-hubspot  # skip the HubSpot checks

Every check is computed from the data itself (not from the generator's settings),
so it is the same analysis a dashboard or bot would do. Exit code 1 if any check fails.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import mean, median

from config import AS_OF, DATA_DIR, TABLES, WINDOW_START, has_env, require_env

RESULTS: list[bool] = []

DATE_COLS = {"hire_date", "contract_start", "renewal_date", "churn_date", "created_date", "close_date",
             "last_activity_date", "month"}
TS_COLS = {"created_at", "resolved_at"}
NUM_COLS = {"employee_count", "seats_purchased", "arr", "company_employees", "amount", "active_users", "logins",
            "dispatch_board_adoption", "mobile_app_adoption", "route_optimization_adoption", "csat"}
BOOL_COLS = {"is_closed", "is_won"}


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def _convert(col: str, v):
    if v is None or v == "":
        return None
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, str):
        if col in BOOL_COLS:
            return v == "true"
        if col in NUM_COLS:
            return float(v)
        if col in TS_COLS:
            return datetime.fromisoformat(v.replace("+00", "+00:00")).date()
        if col in DATE_COLS:
            return date.fromisoformat(v)
    if isinstance(v, datetime):
        return v.date()
    return v


def load_csv() -> dict[str, list[dict]]:
    data = {}
    for t in TABLES:
        with (DATA_DIR / f"{t}.csv").open() as f:
            data[t] = [{k: _convert(k, v) for k, v in row.items()} for row in csv.DictReader(f)]
    return data


def load_db() -> dict[str, list[dict]]:
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        return {t: [{k: _convert(k, v) for k, v in r.items()} for r in conn.execute(f"select * from {t}")]
                for t in TABLES}


# --------------------------------------------------------------------------- #
# Output helpers
# --------------------------------------------------------------------------- #
def section(title: str) -> None:
    print(f"\n{title}\n{'-' * len(title)}")


def check(ok: bool, label: str, detail: str = "") -> None:
    RESULTS.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail else ""))


def pct(n, d) -> str:
    return f"{100 * n / d:.1f}%" if d else "n/a"


def win_rate(opps) -> tuple[int, int]:
    closed = [o for o in opps if o["is_closed"]]
    return sum(o["is_won"] for o in closed), len(closed)


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #
def check_counts(d) -> None:
    section("1. Row counts")
    customers = [a for a in d["accounts"] if a["status"] != "prospect"]
    for t in TABLES:
        print(f"  {t:<24}{len(d[t]):>6}")
    print(f"  {'  of which customers':<24}{len(customers):>6}   (active {sum(a['status'] == 'active' for a in customers)}, "
          f"churned {sum(a['status'] == 'churned' for a in customers)}; plus "
          f"{len(d['accounts']) - len(customers)} prospect companies)")
    check(len(d["team_members"]) == 11, "11 team members (8 AEs + 3 CSMs)")
    check(len(customers) == 300, "300 customer accounts")
    check(1900 <= len(d["contacts"]) <= 2100, "~2,000 contacts", f"{len(d['contacts'])}")
    check(450 <= len(d["opportunities"]) <= 550, "~500 opportunities", f"{len(d['opportunities'])}")
    check(1350 <= len(d["support_tickets"]) <= 1650, "~1,500 support tickets", f"{len(d['support_tickets'])}")
    months = {u["month"] for u in d["product_usage_monthly"]}
    check(len(months) == 24, "usage covers 24 months", f"{min(months)} to {max(months)}")


def check_foreign_keys(d) -> None:
    section("2. Foreign keys and integrity")
    ids = {t: {r["id"] for r in d[t]} for t in TABLES if t != "product_usage_monthly"}
    fks = [
        ("accounts", "owner_id", "team_members"), ("accounts", "csm_id", "team_members"),
        ("contacts", "account_id", "accounts"), ("contacts", "owner_id", "team_members"),
        ("opportunities", "account_id", "accounts"), ("opportunities", "primary_contact_id", "contacts"),
        ("opportunities", "owner_id", "team_members"), ("product_usage_monthly", "account_id", "accounts"),
        ("support_tickets", "account_id", "accounts"), ("support_tickets", "contact_id", "contacts"),
    ]
    for table, col, parent in fks:
        orphans = sum(1 for r in d[table] if r[col] is not None and r[col] not in ids[parent])
        check(orphans == 0, f"{table}.{col} -> {parent}.id", f"{orphans} orphans")
    for t in ids:
        check(len(ids[t]) == len(d[t]), f"{t}.id unique")
    status = {a["id"]: a["status"] for a in d["accounts"]}
    check(all(status[u["account_id"]] != "prospect" for u in d["product_usage_monthly"]),
          "usage and tickets only for customers",
          f"{sum(status[t['account_id']] == 'prospect' for t in d['support_tickets'])} tickets on prospects")
    won_ok = all(status[o["account_id"]] != "prospect" for o in d["opportunities"] if o["is_won"])
    check(won_ok, "every Closed Won deal belongs to a customer account")


def check_partner(d) -> None:
    section("3. Pattern: partner-sourced deals win more and close faster")
    opps = d["opportunities"]
    for src in ["Partner", "Inbound Web", "Event", "Paid", "Outbound"]:
        w, c = win_rate([o for o in opps if o["source"] == src])
        print(f"  {src:<12} win rate {pct(w, c):>6}  ({w}/{c} closed)")
    pw, pc = win_rate([o for o in opps if o["source"] == "Partner"])
    ow, oc = win_rate([o for o in opps if o["source"] != "Partner"])
    print(f"  => Partner {pct(pw, pc)} vs non-partner {pct(ow, oc)}")
    check(pw / pc - ow / oc >= 0.10, "partner win rate is 10+ pts higher", f"+{100 * (pw / pc - ow / oc):.1f} pts")
    faster = 0
    for seg in ["SMB", "Mid-Market", "Enterprise"]:
        days = lambda p: [(o["close_date"] - o["created_date"]).days for o in opps  # noqa: E731
                          if o["is_won"] and o["segment"] == seg and (o["source"] == "Partner") == p]
        part, non = days(True), days(False)
        if part and non:
            faster += median(part) < median(non)
            print(f"  {seg:<11} median days to win: partner {median(part):>5.0f}  vs non-partner {median(non):>5.0f}")
    check(faster >= 2, "partner deals close faster in most segments", f"{faster}/3 segments")


def check_segments(d) -> None:
    section("4. Pattern: Enterprise has bigger deals and longer cycles")
    stats = {}
    for seg in ["SMB", "Mid-Market", "Enterprise"]:
        won = [o for o in d["opportunities"] if o["is_won"] and o["segment"] == seg]
        stats[seg] = (mean(o["amount"] for o in won), median((o["close_date"] - o["created_date"]).days for o in won))
        print(f"  {seg:<11} won {len(won):>3}  avg amount ${stats[seg][0]:>9,.0f}  median cycle {stats[seg][1]:>4.0f} days")
    s, m, e = stats["SMB"], stats["Mid-Market"], stats["Enterprise"]
    check(e[0] > m[0] > s[0], "avg deal size: Enterprise > Mid-Market > SMB")
    check(e[1] > m[1] > s[1], "sales cycle: Enterprise > Mid-Market > SMB")


def check_reps(d) -> None:
    section("5. Pattern: one rep clearly above average, one clearly below")
    names = {t["id"]: t["full_name"] for t in d["team_members"]}
    opps = d["opportunities"]
    deltas = {}
    for rep in sorted({o["owner_id"] for o in opps}):
        mine = [o for o in opps if o["owner_id"] == rep]
        seg = mine[0]["segment"]
        w, c = win_rate(mine)
        sw, sc = win_rate([o for o in opps if o["segment"] == seg and o["owner_id"] != rep])
        deltas[rep] = w / c - sw / sc
        avg_deal = mean(o["amount"] for o in mine if o["is_won"]) if w else 0
        print(f"  {names[rep]:<17} {seg:<11} win {pct(w, c):>6}  vs segment peers {pct(sw, sc):>6}  "
              f"({100 * deltas[rep]:+5.1f} pts)  avg won ${avg_deal:>9,.0f}")
    best, worst = max(deltas, key=deltas.get), min(deltas, key=deltas.get)
    check(deltas[best] >= 0.10, f"top rep is clearly above peers: {names[best]}", f"{100 * deltas[best]:+.1f} pts")
    check(deltas[worst] <= -0.10, f"bottom rep is clearly below peers: {names[worst]}", f"{100 * deltas[worst]:+.1f} pts")


def check_seasonality(d) -> None:
    section("6. Pattern: Q4 seasonality in bookings")
    q = defaultdict(float)
    for o in d["opportunities"]:
        if o["is_won"] and o["close_date"].year == 2025:
            q[(o["close_date"].month - 1) // 3 + 1] += o["amount"]
    total = sum(q.values())
    for k in range(1, 5):
        print(f"  2025 Q{k}  ${q[k]:>12,.0f}  {pct(q[k], total):>6}  {'#' * int(40 * q[k] / total)}")
    check(max(q, key=q.get) == 4 and q[4] / total >= 0.30, "Q4 is the biggest bookings quarter (30%+ of the year)",
          pct(q[4], total))


def check_churn(d) -> None:
    section("7. Pattern: churned accounts show falling usage and rising tickets before churn")
    usage = defaultdict(dict)
    for u in d["product_usage_monthly"]:
        usage[u["account_id"]][u["month"]] = u
    tickets = defaultdict(list)
    for t in d["support_tickets"]:
        tickets[t["account_id"]].append(t["created_at"])

    def mstart(dt, back):
        y, m = divmod(dt.year * 12 + dt.month - 1 - back, 12)
        return date(y, m + 1, 1)

    def util(acc, months):
        rows = [usage[acc][m] for m in months if m in usage[acc]]
        return mean(r["active_users"] / r["seats_purchased"] for r in rows) if len(rows) == len(months) else None

    churned = [a for a in d["accounts"] if a["status"] == "churned"]
    ratios, t_recent, t_base, n_t = [], 0, 0, 0
    for a in churned:
        cm = a["churn_date"].replace(day=1)
        late, base = util(a["id"], [mstart(cm, 1), mstart(cm, 2)]), util(a["id"], [mstart(cm, 4), mstart(cm, 5), mstart(cm, 6)])
        if late and base:
            ratios.append(late / base)
        if a["churn_date"] - timedelta(days=270) >= max(WINDOW_START, a["contract_start"]):
            n_t += 1
            for c in tickets[a["id"]]:
                days = (a["churn_date"] - c).days
                t_recent += 0 < days <= 90
                t_base += 90 < days <= 270
    healthy = []
    for a in d["accounts"]:
        if a["status"] == "active":
            late = util(a["id"], [date(2026, 10, 1), date(2026, 11, 1)])
            base = util(a["id"], [date(2026, 5, 1), date(2026, 6, 1), date(2026, 7, 1)])
            if late and base:
                healthy.append(late / base)
    churn_ratio, healthy_ratio = mean(ratios), median(healthy)
    print(f"  Seat utilization, last 2 months before churn vs months 4-6 before: {churn_ratio:.2f}x  "
          f"({len(ratios)} churned accounts)")
    print(f"  Same comparison for active accounts (Oct-Nov vs May-Jul 2026, median): {healthy_ratio:.2f}x")
    t_ratio = t_recent / (t_base / 2) if t_base else float("inf")
    print(f"  Tickets per 90 days, last 90 days before churn vs the 180 days before that: "
          f"{t_recent} vs {t_base / 2:.0f}  => {t_ratio:.1f}x  ({n_t} churned accounts with enough history)")
    check(churn_ratio < 0.75 and healthy_ratio > 0.9, "usage falls before churn, not for healthy accounts")
    check(t_ratio >= 1.8, "ticket volume rises in the 90 days before churn", f"{t_ratio:.1f}x")


NICK = {"bob": "robert", "bill": "william", "jim": "james", "mike": "michael", "rick": "richard",
        "joe": "joseph", "tom": "thomas", "chris": "christopher", "dan": "daniel", "matt": "matthew",
        "tony": "anthony", "steve": "steven", "andy": "andrew", "josh": "joshua", "ken": "kenneth",
        "liz": "elizabeth", "jen": "jennifer", "kate": "katherine", "maggie": "margaret", "pat": "patricia",
        "becky": "rebecca", "sam": "samantha", "jess": "jessica", "vicky": "victoria", "alex": "alexander",
        "ben": "benjamin", "nick": "nicholas", "jon": "jonathan", "tim": "timothy", "greg": "gregory"}


def check_mess(d) -> None:
    section("8. Planted mess is present (for the Week 3 hygiene bot)")
    contacts = d["contacts"]

    def norm_email(e):
        if not e:
            return None
        local, _, dom = e.strip().lower().partition("@")
        return f"{local.split('+')[0]}@{dom}"

    def name_key(c):
        first = (c["first_name"] or "").strip().lower()
        first = NICK.get(first, first)
        return (first, (c["last_name"] or "").strip().lower(), (c["company_domain"] or "").lower())

    by_email, by_name = Counter(norm_email(c["email"]) for c in contacts), Counter(name_key(c) for c in contacts)
    dup_ids = {c["id"] for c in contacts if (c["email"] and by_email[norm_email(c["email"])] > 1) or by_name[name_key(c)] > 1}
    dup_groups = len({norm_email(c["email"]) for c in contacts if c["id"] in dup_ids})
    stale = [o for o in d["opportunities"] if not o["is_closed"] and (AS_OF - o["last_activity_date"]).days >= 30]
    two_letter = re.compile(r"^[A-Z]{2}$")
    checks = [
        ("likely duplicate contacts (same email ignoring case/+tag, or same name + company domain)",
         len(dup_ids), len(dup_ids) >= 150, f"{len(dup_ids)} records in ~{dup_groups} groups"),
        ("contacts missing email", sum(c["email"] is None for c in contacts), None, None),
        ("contacts missing lead source", sum(c["lead_source"] is None for c in contacts), None, None),
        ("contacts missing title", sum(c["title"] is None for c in contacts), None, None),
        ("accounts missing industry", sum(a["industry"] is None for a in d["accounts"]), None, None),
        ("customer accounts with no owner",
         sum(a["owner_id"] is None and a["status"] != "prospect" for a in d["accounts"]), None, None),
        ("Closed Lost deals with no loss reason",
         sum(o["stage"] == "Closed Lost" and not o["loss_reason"] for o in d["opportunities"]), None, None),
        ("open deals with no amount", sum(not o["is_closed"] and o["amount"] is None for o in d["opportunities"]), None, None),
        ("open deals with no activity for 30+ days", len(stale), len(stale) >= 15, None),
        ("open deals with a past close date",
         sum(not o["is_closed"] and o["close_date"] < AS_OF for o in d["opportunities"]), None, None),
        ("states not written as a 2-letter code",
         sum(bool(r["state"]) and not two_letter.match(r["state"]) for r in d["contacts"] + d["accounts"]), None, None),
        ("titles in all-lowercase or ALL-CAPS",
         sum(bool(c["title"]) and (c["title"] == c["title"].lower() or c["title"] == c["title"].upper())
             for c in contacts), None, None),
    ]
    for label, n, ok, detail in checks:
        check(ok if ok is not None else n > 0, label, detail or str(n))
    open_n = sum(not o["is_closed"] for o in d["opportunities"])
    print(f"  ({len(stale)} of {open_n} open deals are stale; oldest last touch "
          f"{max((AS_OF - o['last_activity_date']).days for o in stale)} days ago)")


def check_hubspot(d) -> None:
    section("9. HubSpot sync")
    from hubspot import HubSpot  # local module
    hs = HubSpot(require_env("HUBSPOT_TOKEN"))
    with (DATA_DIR / "hubspot_subset.csv").open() as f:
        expected = Counter(r["object_type"] for r in csv.DictReader(f))
    for obj, plural in [("company", "companies"), ("contact", "contacts"), ("deal", "deals"), ("ticket", "tickets")]:
        n = hs.count_with_property(plural, "supabase_id")
        if obj == "contact":  # Week 2 lead routing adds the leads it assigns
            check(n >= expected[obj], f"HubSpot {plural} with a supabase_id",
                  f"{n} found: {expected[obj]} from Week 1 + {n - expected[obj]} added by lead routing")
        else:
            check(n == expected[obj], f"HubSpot {plural} with a supabase_id", f"{n} found, {expected[obj]} expected")
    account_of = {o["id"]: o["account_id"] for o in d["opportunities"]}
    sample = hs.sample_deals_with_companies(5)
    linked = sum(account_of.get(deal) in companies for deal, companies in sample)
    check(bool(sample) and linked == len(sample), "sampled deals are linked to the right company",
          f"{linked}/{len(sample)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["db", "csv"], default="db" if has_env("SUPABASE_DB_URL") else "csv")
    ap.add_argument("--no-hubspot", action="store_true")
    args = ap.parse_args()
    print(f"Validating Routelark data from {'Supabase' if args.source == 'db' else 'data/*.csv'} (as of {AS_OF})")
    d = load_db() if args.source == "db" else load_csv()
    for fn in (check_counts, check_foreign_keys, check_partner, check_segments, check_reps,
               check_seasonality, check_churn, check_mess):
        fn(d)
    if not args.no_hubspot and has_env("HUBSPOT_TOKEN"):
        check_hubspot(d)
    elif not args.no_hubspot:
        print("\n(HubSpot checks skipped: HUBSPOT_TOKEN not set)")
    passed = sum(RESULTS)
    print(f"\n{passed}/{len(RESULTS)} checks passed")
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
