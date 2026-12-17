"""Scorecard for the CRM hygiene bot, graded against ANSWER_KEY.md.

The answer key lists every planted problem across all seeded records; only records loaded into HubSpot
count here. Reads Supabase (hygiene_runs, hygiene_changes, hygiene_queue, contacts) and HubSpot, and checks:
  1. recall per category: auto-fixes from the audit log, review issues from the queue, gaps from the data
  2. duplicates: recall and precision of the pairs raised, plus must-not-pair traps
  3. safety: every audited fix is live in HubSpot, no issue has two rows or tasks,
     no merge without MERGE written in its task
  4. before/after: open findings and data quality from the first and latest runs

Success bar: >= 95% recall on auto-fix and review categories, duplicates >= 90% recall and
>= 95% precision, 0 traps paired, 0 duplicate tasks, 0 merges without MERGE. Exit code 1 if any check fails.
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict

import psycopg

from config import ANSWER_KEY_PATH, require_env
from hubspot import HubSpot
from hygiene.checks import _company_key, find_gaps, unfixable
from hygiene.queue import parse_decision
from hygiene.rules import normalize_state
from hygiene.snapshot import load_snapshot

RESULTS: list[bool] = []
MISSES: list[str] = []


def section(title):
    print(f"\n{title}\n{'-' * len(title)}")


def check(ok, label, detail=""):
    RESULTS.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  ({detail})" if detail else ""))


def key_ids(text: str, heading: str) -> set[str]:
    section_text = text.split(f"**{heading}**")[1].split("**")[0]
    return set(re.findall(r"`((?:con|acc|opp)_\d+)`", section_text))


def recall(label, truth: set, found: set, bar=0.95, why=None):
    hit = truth & found
    r = len(hit) / len(truth) if truth else 1.0
    check(r >= bar, f"{label}: {len(hit)}/{len(truth)} found", f"recall {r:.0%}")
    for sid in sorted(truth - found):
        MISSES.append(f"{label}: {sid}" + (f" ({why(sid)})" if why else ""))


def main() -> None:
    key = ANSWER_KEY_PATH.read_text()
    hs = HubSpot(require_env("HUBSPOT_TOKEN"))
    with psycopg.connect(require_env("SUPABASE_DB_URL"), connect_timeout=15) as conn:
        runs = conn.execute("select id, counts, open_findings, quality_score from hygiene_runs "
                            "where finished_at is not null order by id").fetchall()
        if not runs:
            sys.exit("No finished hygiene runs yet: run src/hygiene_bot.py first.")
        changes = conn.execute("select record_sid, property, after, category, hs_id, object from hygiene_changes "
                               "order by id").fetchall()
        queue = conn.execute("select record_sid, issue_type, task_id, status from hygiene_queue").fetchall()
        merged_away = {r[0] for r in conn.execute("select before from hygiene_changes where category = 'merge'")}
        account_of = dict(conn.execute("select id, account_id from contacts").fetchall())
        s = load_snapshot(hs, conn)

    contacts = {c.sid: c for c in s.contacts}
    in_hs = set(contacts) | {c.sid for c in s.companies} | {d.sid for d in s.deals}
    planted = lambda heading: key_ids(key, heading) & (in_hs | merged_away)  # noqa: E731
    fixed = defaultdict(set)
    for sid, prop, after, cat, *_ in changes:
        fixed[cat].add(sid)
    unfix = set(unfixable(s)["state"])
    print(f"Scoring {len(runs)} runs · {len(changes)} audited changes · {len(queue)} queue rows · "
          f"{len(contacts)} contacts / {len(s.companies)} companies / {len(s.deals)} deals in HubSpot")

    section("1. Auto-fixes (from the audit log)")
    found_state = fixed["state"] | unfix
    state_why = lambda sid: f"value now {getattr(contacts.get(sid), 'state', None)!r}"  # noqa: E731
    recall("contact states", planted("Contact state written inconsistently"), found_state, why=state_why)
    recall("account states", planted("Account state written inconsistently"), found_state)
    titled = {sid for sid in planted("Contact title casing / abbreviations") if contacts.get(sid) and
              (contacts[sid].title or sid in fixed["title"])}
    no_title = len(planted("Contact title casing / abbreviations")) - len(titled)
    recall("titles", titled, fixed["title"],
           why=lambda sid: f"title now {contacts[sid].title!r}")
    print(f"      {no_title} more planted title problems sit on contacts whose title is now empty: counted as missing title")
    unlinked = planted("Leads at a customer's domain but not linked to the account")
    already = {sid for sid in unlinked if contacts.get(sid) and contacts[sid].company_ids}
    print(f"      account links: {len(unlinked)} planted in HubSpot, {len(already)} already linked by HubSpot's "
          f"automatic domain association on import; the bot linked {len(fixed['account_link'])} others")
    hs_co = {c.hs_id: c.sid for c in s.companies}
    wrong_links = [sid for sid, prop, after, cat, *_ in changes
                   if cat == "account_link" and account_of.get(sid) and hs_co.get(after) != account_of[sid]]
    check(not wrong_links, "every account link the bot added matches the contact's account in Supabase",
          f"{len(fixed['account_link'])} links" + (f", wrong: {wrong_links}" if wrong_links else ""))

    section("2. Review queue (HubSpot tasks)")
    raised = defaultdict(set)
    for sid, kind, task, status in queue:
        raised[kind].add(sid)
    for heading, kind in [("Closed Lost deals with no loss reason", "loss_reason"),
                          ("Open deals with no amount", "no_amount"),
                          ("Stale open deals (no activity in 30+ days)", "stale"),
                          ("Open deals with a close date in the past", "past_due"),
                          ("Customer accounts with no owner", "no_owner")]:
        recall(kind.replace("_", " "), planted(heading), raised[kind])

    section("3. Digest-only gaps")
    gaps = find_gaps(s)
    for heading, gap in [("Contacts missing email", "contact_email"), ("Contacts missing lead source", "contact_lead_source"),
                         ("Contacts missing title", "contact_title"), ("Accounts missing industry", "company_industry")]:
        truth = planted(heading) - merged_away
        recall(gap.replace("_", " "), truth, set(gaps[gap]))
        extra = set(gaps[gap]) - truth
        if extra:
            print(f"      +{len(extra)} not in the key (leads created after seeding, e.g. Week 2 test leads)")

    section("4. Duplicates")
    true_pairs = {frozenset(p) for p in re.findall(r"\| `(con_\d+)` \| `(con_\d+)` \|", key)}
    true_pairs = {p for p in true_pairs if p <= (in_hs | merged_away)}
    found_pairs = {frozenset(sid.split("|")) for sid, kind, *_ in queue if kind == "duplicate"}
    hit = true_pairs & found_pairs
    r = len(hit) / len(true_pairs) if true_pairs else 1.0
    p = len(hit) / len(found_pairs) if found_pairs else 1.0
    check(r >= 0.90, f"duplicate recall: {len(hit)}/{len(true_pairs)} pairs in HubSpot raised", f"{r:.0%}")
    check(p >= 0.95, f"duplicate precision: {len(hit)}/{len(found_pairs)} raised pairs are real", f"{p:.0%}")
    MISSES.extend(f"duplicate pair missed: {'|'.join(sorted(x))}" for x in true_pairs - found_pairs)
    MISSES.extend(f"duplicate pair raised but not in key: {'|'.join(sorted(x))}" for x in found_pairs - true_pairs)
    by_name = defaultdict(list)
    for c in s.contacts:
        if c.first and c.last:
            by_name[(c.first.strip().lower(), c.last.strip().lower())].append(c)
    traps = {frozenset((a.sid, b.sid)) for group in by_name.values() for i, a in enumerate(group) for b in group[i + 1:]
             if _company_key(a) and _company_key(b) and _company_key(a) != _company_key(b)}
    paired = traps & found_pairs
    check(not paired, f"traps: {len(traps)} same-name contacts at different companies, none paired",
          ", ".join("|".join(sorted(x)) for x in paired))

    section("5. Safety")
    live = {(c.sid, "state"): c.state for c in s.contacts} | {(c.sid, "jobtitle"): c.title for c in s.contacts}
    live |= {(c.sid, "firstname"): c.first for c in s.contacts} | {(c.sid, "lastname"): c.last for c in s.contacts}
    live |= {(co.sid, "state"): co.state for co in s.companies}
    reverted = [(sid, prop) for sid, prop, after, cat, *_ in changes
                if cat in ("state", "title", "name") and (sid, prop) in live and live[(sid, prop)] != after
                and normalize_state(live[(sid, prop)]) != after]
    check(not reverted, "every audited fix is still live in HubSpot (or has since been edited to a clean value)",
          f"{len(reverted)} differ: {reverted[:5]}" if reverted else "")
    per_issue = Counter((sid, kind) for sid, kind, *_ in queue)
    tasks_by_issue = Counter(task for sid, kind, task, status in queue if task)
    dupe_rows = [k for k, n in per_issue.items() if n > 1]
    check(not dupe_rows, "no issue has more than one queue row or task",
          f"{len(queue)} rows, {len(tasks_by_issue)} tasks")
    merged_rows = [(sid, task) for sid, kind, task, status in queue if status == "merged"]
    bodies = hs.read_tasks([t for _, t in merged_rows if t]) if merged_rows else {}
    bad = [sid for sid, t in merged_rows if parse_decision((bodies.get(t) or {}).get("hs_task_body")) != "MERGE"]
    merges = sum(1 for *_, cat, _h, _o in changes if cat == "merge")
    check(not bad and merges == len(merged_rows), f"{merges} merges, each with MERGE written in its task",
          f"without MERGE: {bad}" if bad else "")
    statuses = Counter(status for *_, status in queue)
    print(f"      queue: {dict(statuses)}")

    section("6. Before / after")
    first, latest = runs[0], runs[-1]
    before_q = first[1].get("quality_before")
    print(f"  data quality: {before_q:.1f}% clean before the first run -> {float(latest[3]):.1f}% after run {latest[0]}")
    print(f"  records with an open finding: {first[1].get('flagged_before')} -> {latest[2]}")
    fixes = Counter()
    for _, counts, *_ in runs:
        fixes.update(counts.get("fixes", {}))
    print(f"  auto-fixed across all runs: {sum(fixes.values())} ({dict(fixes)})")

    if MISSES:
        section("Missed and why")
        for m in MISSES[:40]:
            print(f"  - {m}")
    passed = sum(RESULTS)
    print(f"\n{passed}/{len(RESULTS)} checks passed")
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
