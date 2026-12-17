"""Check every routing decision n8n made, using an independent Python implementation.

Reads Supabase (lead_routing_log, contacts, accounts, team_members) and checks:
  1. coverage: no unrouted backlog left, nothing routed twice, owners written to contacts
  2. each decision follows the rules (account match, duplicate, Cold -> nurture, segment by size)
  3. lead scores, recomputed here in Python from the same inputs, match n8n's
  4. round-robin: owner = AEs[slot % n] for every rotation, slots unique, load balanced
  5. HubSpot sync and Slack notification flags, plus a HubSpot spot check
  6. the simulator's expected route for every test lead (if a simulation ran)

Exit code 1 if any check fails.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from statistics import median

import psycopg
from psycopg.rows import dict_row

from config import ROOT, has_env, require_env

RESULTS: list[bool] = []
MANIFEST = ROOT / ".n8n-data" / "last_simulation.json"


def section(title):
    print(f"\n{title}\n{'-' * len(title)}")


def check(ok, label, detail=""):
    RESULTS.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail else ""))


# --------------------------------------------------------------------------- #
# Independent re-implementation of the scoring rules (n8n/code/normalize_and_score.js)
# --------------------------------------------------------------------------- #
SOURCES = {"inbound web": "Inbound Web", "inbound": "Inbound Web", "web": "Inbound Web", "outbound": "Outbound",
           "partner": "Partner", "referral": "Partner", "event": "Event", "trade show": "Event", "paid": "Paid"}
EXPANSIONS = {"vp field ops": "VP of Field Operations", "dir. field ops": "Director of Field Operations",
              "coo": "Chief Operating Officer", "cfo": "Chief Financial Officer", "ceo": "Chief Executive Officer",
              "ops mgr": "Operations Manager", "svc manager": "Service Manager", "gm": "General Manager"}


def clean(v):
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v).strip())
    return s or None


def expected_score(fields: dict) -> int:
    title = clean(fields.get("title"))
    title = EXPANSIONS.get(title.lower(), title) if title else None
    t = (title or "").lower()
    seniority = (0 if not t else 35 if re.search(r"\b(chief|ceo|coo|cfo|cto|owner|president|founder)\b", t)
                 else 32 if re.search(r"\bvp\b|vice president", t) else 28 if re.search(r"director|head of", t)
                 else 18 if re.search(r"manager|supervisor|lead\b", t) else 8)
    src = clean(fields.get("lead_source"))
    source = {"Partner": 25, "Inbound Web": 20, "Event": 15, "Paid": 10, "Outbound": 8}.get(
        SOURCES.get(src.lower()) if src else None, 5)
    emp = clean(fields.get("company_employees"))
    n = int(emp.replace(",", "")) if emp and re.fullmatch(r"[\d,]+", emp) else None
    size = 5 if n is None else 25 if 50 <= n <= 10000 else 15 if n >= 15 else 5
    email = clean(fields.get("email"))
    email_ok = bool(email and re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email.lower()))
    complete = (5 if email_ok else 0) + (4 if clean(fields.get("first_name")) and clean(fields.get("last_name")) else 0) \
        + (3 if title else 0) + (3 if clean(fields.get("company_name")) else 0)
    return seniority + source + size + complete


def payload_fields(p: dict) -> dict:
    """Map a raw web-form payload to contact field names (same aliases the workflow accepts)."""
    g = lambda *keys: next((p[k] for k in keys if p.get(k) not in (None, "")), None)  # noqa: E731
    return {"first_name": g("first_name", "firstname"), "last_name": g("last_name", "lastname"),
            "email": g("email"), "title": g("title", "jobtitle"), "company_name": g("company_name", "company"),
            "company_employees": g("company_employees", "employees"), "lead_source": g("lead_source", "source")}


def segment_for(n):
    return None if n is None else "SMB" if n < 200 else "Mid-Market" if n < 2000 else "Enterprise"


# --------------------------------------------------------------------------- #
def main() -> None:
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        log = conn.execute("select * from lead_routing_log order by id").fetchall()
        contacts = {c["id"]: c for c in conn.execute("select * from contacts")}
        accounts = {a["domain"]: a for a in conn.execute("select * from accounts")}
        team = {t["id"]: t for t in conn.execute("select * from team_members")}
        backlog_left = conn.execute(
            "select count(*) as n from contacts where owner_id is null and routed_at is null").fetchone()["n"]
    aes = defaultdict(list)
    for t in sorted(team.values(), key=lambda t: t["id"]):
        if t["role"] == "AE":
            aes[t["segment"]].append(t["id"])

    print(f"Validating {len(log)} routing decisions from Supabase")
    by_route = Counter(r["route"] for r in log)
    print("  " + " · ".join(f"{k} {v}" for k, v in by_route.most_common()))

    # 1. Coverage -------------------------------------------------------------
    section("1. Coverage")
    check(backlog_left == 0, "no unrouted backlog left", f"{backlog_left} contacts without owner or routing")
    sweep_ids = Counter(r["contact_id"] for r in log if r["trigger_source"] == "backlog_sweep")
    check(all(v == 1 for v in sweep_ids.values()), "every backlog contact routed exactly once",
          f"{len(sweep_ids)} contacts")
    latest = {}
    for r in log:
        if r["contact_id"]:
            latest[r["contact_id"]] = r
    mismatched = [cid for cid, r in latest.items()
                  if r["assigned_owner_id"] and contacts[cid]["owner_id"] != r["assigned_owner_id"]]
    check(not mismatched, "contact owner matches its latest routing decision", f"{len(mismatched)} mismatches")

    # 2. Rules ------------------------------------------------------------------
    section("2. Each decision follows the routing rules")
    problems = defaultdict(list)
    for r in log:
        c = contacts.get(r["contact_id"]) if r["contact_id"] else None
        fields = payload_fields(r["payload"]) if r["payload"] else c
        domain = (c or {}).get("company_domain") or ""
        acc = accounts.get(domain.lower()) if domain else None
        route, owner = r["route"], r["assigned_owner_id"]
        if route == "rejected":
            ok = r["contact_id"] is None
        elif route == "duplicate":
            orig = contacts.get(r["duplicate_of"])
            ok = bool(orig) and orig["owner_id"] == owner and (
                r["duplicate_of"] < r["contact_id"] or r["duplicate_of"] == r["contact_id"])
        elif route == "existing_customer":
            ok = bool(acc) and acc["status"] != "prospect" and (
                owner == acc["owner_id"] if acc["owner_id"] else owner in aes[acc["segment"]] and r["rotation_slot"] is not None
            ) and r["notify_csm_id"] == (acc["csm_id"] if acc["status"] == "active" else None)
        elif route == "existing_prospect":
            ok = bool(acc) and acc["status"] == "prospect" and owner == acc["owner_id"]
        elif route == "nurture":
            ok = owner is None and r["lead_score"] < 50 and not acc
        elif route == "needs_enrichment":
            ok = r["segment"] == "SMB" and owner in aes["SMB"] and r["lead_score"] >= 50 and not acc
        else:  # round_robin
            emp = clean(fields.get("company_employees"))
            n = int(emp.replace(",", "")) if emp else None
            ok = r["segment"] == segment_for(n) and owner in aes[r["segment"]] and r["lead_score"] >= 50 and not acc
        if not ok:
            problems[route].append(r["id"])
    for route in sorted(by_route):
        bad = problems.get(route, [])
        check(not bad, f"{route}: {by_route[route]} decisions", f"bad log ids {bad[:8]}" if bad else "")

    # 3. Scores -----------------------------------------------------------------
    section("3. Lead scores recomputed in Python match n8n")
    diffs = []
    for r in log:
        fields = payload_fields(r["payload"]) if r["payload"] else contacts.get(r["contact_id"])
        if fields is None or r["lead_score"] is None:
            continue
        if expected_score(fields) != r["lead_score"]:
            diffs.append((r["id"], r["lead_score"], expected_score(fields)))
    check(not diffs, "scores agree", f"{len(log) - len(diffs)}/{len(log)}" + (f"; e.g. {diffs[:3]}" if diffs else ""))
    grades = Counter(r["lead_grade"] for r in log if r["lead_grade"])
    print(f"  grades: {dict(grades)}")

    # 4. Round-robin ------------------------------------------------------------
    section("4. Round-robin")
    for seg, reps in aes.items():
        rot = [r for r in log if r["rotation_slot"] is not None and r["segment"] == seg]
        if not rot:
            continue
        slots = [r["rotation_slot"] for r in rot]
        right = all(r["assigned_owner_id"] == reps[r["rotation_slot"] % len(reps)] for r in rot)
        load = Counter(r["assigned_owner_id"] for r in rot)
        spread = max(load.values()) - min(load.get(rep, 0) for rep in reps)
        names = ", ".join(f"{team[rep]['full_name'].split()[0]} {load.get(rep, 0)}" for rep in reps)
        check(right and len(set(slots)) == len(slots) and spread <= 1,
              f"{seg}: {len(rot)} rotations, each slot used once, balanced", names)

    # 5. Sync -------------------------------------------------------------------
    section("5. HubSpot and Slack")
    to_sync = [r for r in log if r["route"] not in ("duplicate", "rejected")]
    synced = sum(r["hubspot_synced"] for r in to_sync)
    check(synced == len(to_sync), "routed contacts synced to HubSpot", f"{synced}/{len(to_sync)}")
    errors = [r for r in log if r["error"]]
    check(not errors, "no errors logged", "; ".join(f"{r['id']}: {r['error'][:80]}" for r in errors[:3]))
    web = [r for r in log if r["trigger_source"] == "webhook" and r["route"] != "nurture"]
    if has_env("SLACK_WEBHOOK_URL"):
        sent = sum(r["slack_notified"] for r in web)
        check(sent == len(web), "Slack message for every routed web lead", f"{sent}/{len(web)}")
    else:
        print("  (Slack check skipped: SLACK_WEBHOOK_URL not set)")
    speeds = [(r["routed_at"] - r["received_at"]).total_seconds() for r in log if r["trigger_source"] == "webhook"]
    if speeds:
        print(f"  speed to lead (web form -> assigned): median {median(speeds):.1f}s, max {max(speeds):.1f}s")
    if has_env("HUBSPOT_TOKEN"):
        from hubspot import HubSpot
        hs = HubSpot(require_env("HUBSPOT_TOKEN"))
        sample = [r for r in to_sync if r["assigned_owner_id"]][-5:]
        ok = 0
        for r in sample:
            body = {"idProperty": "supabase_id", "inputs": [{"id": r["contact_id"]}],
                    "properties": ["rl_assigned_rep", "rl_lead_score"]}
            res = hs.request("POST", "/crm/v3/objects/contacts/batch/read", json=body).get("results", [])
            props = res[0]["properties"] if res else {}
            ok += props.get("rl_assigned_rep") == team[r["assigned_owner_id"]]["full_name"] \
                and str(props.get("rl_lead_score")) == str(r["lead_score"])
        check(ok == len(sample), "HubSpot spot check: rep and score on the contact", f"{ok}/{len(sample)}")

    # 6. Simulator expectations ---------------------------------------------------
    if MANIFEST.exists():
        section("6. Simulated test leads got the expected route")
        sim = json.loads(MANIFEST.read_text())
        web_rows = [r for r in log if r["trigger_source"] == "webhook"]
        wrong = []
        for item in sim:
            p = item["lead"]
            match = [r for r in web_rows if r["payload"] == p]
            got = match[-1]["route"] if match else "missing"
            if got != item["expected_route"]:
                wrong.append(f"{item['case']}: expected {item['expected_route']}, got {got}")
        check(not wrong, f"{len(sim) - len(wrong)}/{len(sim)} test leads routed as expected", "; ".join(wrong[:3]))

    passed = sum(RESULTS)
    print(f"\n{passed}/{len(RESULTS)} checks passed")
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
