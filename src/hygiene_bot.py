"""Weekly CRM hygiene bot for Routelark's HubSpot.

Each run:
  1. acts on review decisions (MERGE / KEEP written in a task, completed or deleted tasks)
  2. auto-fixes safe formatting (states, titles, names) and adds missing contact->company links
  3. raises one HubSpot task per new risky issue (duplicates, deal gaps, unowned customers)
  4. posts a Slack digest that leads with pipeline dollars at risk
Every write is logged in Supabase (hygiene_changes); a safety brake stops unexpectedly large runs.

Usage:
    python src/hygiene_bot.py               # the weekly run
    python src/hygiene_bot.py --dry-run     # show the plan, write nothing anywhere
    python src/hygiene_bot.py --no-slack    # run without posting the digest
    python src/hygiene_bot.py --reset       # demo reset: archive bot tasks and merged survivors,
                                            # clear the hygiene tables; then run load_hubspot.py
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

import psycopg
import requests

from config import AS_OF, has_env, require_env
from hubspot import HubSpot, HubSpotError
from hygiene.checks import DupPair, Fix, Issue, find_duplicates, find_gaps, find_issues, plan_fixes, unfixable
from hygiene.digest import pipeline_at_risk, quality_score, render_digest
from hygiene.queue import (QueueRow, TaskState, company_task, deal_task, duplicate_task, group_deal_issues,
                           parse_decision, plan_sync)
from hygiene.snapshot import Snapshot, load_snapshot

MAX_CHANGES = 500
MAX_SHARE = 0.40
GAP_LABEL = {"contact_email": "contact emails", "contact_lead_source": "lead sources",
             "contact_title": "job titles", "company_industry": "company industries"}


def check_brake(fixes: list[Fix], s: Snapshot, max_changes: int) -> str | None:
    """Reason to stop before writing anything, or None."""
    if len(fixes) > max_changes:
        return f"{len(fixes)} planned changes is more than the limit of {max_changes}"
    totals = {"contacts": len(s.contacts), "companies": len(s.companies), "deals": len(s.deals)}
    touched: dict[str, set] = defaultdict(set)
    for f in fixes:
        touched[f.obj].add(f.sid)
    for obj, sids in touched.items():
        if totals.get(obj) and len(sids) / totals[obj] > MAX_SHARE:
            return f"{len(sids)} of {totals[obj]} {obj} would change, more than {MAX_SHARE:.0%}"
    return None


# ------------------------------------------------------------------ helpers
def post_slack(text: str, enabled: bool) -> bool:
    if not enabled or not has_env("SLACK_WEBHOOK_URL"):
        print("  (Slack skipped)")
        return False
    r = requests.post(require_env("SLACK_WEBHOOK_URL"), json={"text": text}, timeout=15)
    print(f"  Slack: {r.status_code}")
    return r.ok


def read_queue(conn) -> list[QueueRow]:
    return [QueueRow(*r) for r in conn.execute(
        "select record_sid, issue_type, task_id, status from hygiene_queue order by id")]


def read_task_states(hs: HubSpot, rows: list[QueueRow]) -> dict[str, TaskState]:
    ids = sorted({r.task_id for r in rows if r.status == "open" and r.task_id})
    raw = hs.read_tasks(ids) if ids else {}
    return {i: TaskState(p.get("hs_task_status") or "", parse_decision(p.get("hs_task_body"))) for i, p in raw.items()}


def flagged_sids(fixes, issues, gaps, unfix, pairs) -> set[str]:
    out = {f.sid for f in fixes} | {i.record_sid for i in issues} | {x for v in gaps.values() for x in v}
    out |= {x for v in unfix.values() for x in v}
    out |= {c.sid for p in pairs for c in (p.survivor, p.loser)}
    return out


def log_change(conn, run_id: int, obj: str, sid: str, hs_id: str, prop: str, before, after, category: str):
    conn.execute("insert into hygiene_changes (run_id, object, record_sid, hs_id, property, before, after, category) "
                 "values (%s, %s, %s, %s, %s, %s, %s, %s)", (run_id, obj, sid, hs_id, prop, before, after, category))


def set_status(conn, row: QueueRow, status: str, hs_record_id: str | None = None):
    conn.execute("update hygiene_queue set status = %s, closed_at = now(), hs_record_id = coalesce(%s, hs_record_id) "
                 "where record_sid = %s and issue_type = %s", (status, hs_record_id, row.record_sid, row.issue_type))


def upsert_queue(conn, run_id, record_sid, issue_type, obj, hs_id, task_id, detail):
    conn.execute(
        "insert into hygiene_queue (record_sid, issue_type, object, hs_record_id, task_id, detail, opened_run) "
        "values (%s, %s, %s, %s, %s, %s, %s) on conflict (record_sid, issue_type) do update set "
        "status = 'open', task_id = excluded.task_id, hs_record_id = excluded.hs_record_id, "
        "detail = excluded.detail, opened_run = excluded.opened_run, opened_at = now(), closed_at = null",
        (record_sid, issue_type, obj, hs_id, task_id, json.dumps(detail, default=str), run_id))


# ------------------------------------------------------------------ steps
def execute_merges(hs, conn, run_id, plan, s: Snapshot) -> int:
    by_sid = {c.sid: c for c in s.contacts}
    merged = 0
    for row, _pair in plan.merge:
        survivor_sid, loser_sid = row.record_sid.split("|")
        surv, loser = by_sid[survivor_sid], by_sid[loser_sid]
        try:
            new_id = hs.merge_contacts(surv.hs_id, loser.hs_id)
        except HubSpotError as e:
            print(f"  merge {row.record_sid} failed: {str(e)[:150]}")
            continue
        log_change(conn, run_id, "contacts", survivor_sid, new_id, "merge", loser_sid, new_id, "merge")
        set_status(conn, row, "merged", new_id)
        merged += 1
    return merged


def apply_fixes(hs, conn, run_id, fixes: list[Fix]) -> Counter:
    updates: dict[tuple[str, str], dict] = defaultdict(dict)
    links = []
    for f in fixes:
        if f.category == "account_link":
            links.append((f.hs_id, f.after))
        else:
            updates[(f.obj, f.hs_id)][f.prop] = f.after
    for obj in ("contacts", "companies"):
        batch = [(hs_id, props) for (o, hs_id), props in updates.items() if o == obj]
        if batch:
            hs.batch_update(obj, batch)
    if links:
        hs.associate("contacts", "companies", links)
    for f in fixes:
        log_change(conn, run_id, f.obj, f.sid, f.hs_id, f.prop, f.before, f.after, f.category)
    return Counter(f.category for f in fixes)


def create_tasks(hs, conn, run_id, items: list, due: date) -> int:
    pairs = [x for x in items if isinstance(x, DupPair)]
    issues = [x for x in items if isinstance(x, Issue)]
    created = 0
    for p in pairs:
        tid = hs.create_tasks([duplicate_task(p, due)])[0]
        upsert_queue(conn, run_id, p.key, "duplicate", "contacts", p.survivor.hs_id, tid,
                     {"reason": p.reason, "survivor": p.survivor.sid, "loser": p.loser.sid})
        created += 1
    for sid, group in group_deal_issues([i for i in issues if i.obj == "deals"]).items():
        tid = hs.create_tasks([deal_task(group, due)])[0]
        for i in group:
            upsert_queue(conn, run_id, sid, i.issue_type, "deals", i.hs_id, tid, {**i.detail, "rep": i.rep})
        created += 1
    for i in (i for i in issues if i.obj == "companies"):
        tid = hs.create_tasks([company_task(i, due)])[0]
        upsert_queue(conn, run_id, i.record_sid, i.issue_type, "companies", i.hs_id, tid, i.detail)
        created += 1
    return created


def reset(hs: HubSpot, conn) -> None:
    rows = conn.execute("select task_id, status, hs_record_id from hygiene_queue").fetchall()
    tasks = {t for t, _, _ in rows if t}
    survivors = {h for _, st, h in rows if st == "merged" and h}
    for obj, ids in (("tasks", tasks), ("contacts", survivors)):
        for i in ids:
            try:
                hs.archive(obj, i)
            except HubSpotError as e:
                print(f"  could not archive {obj} {i}: {str(e)[:120]}")
    conn.execute("truncate hygiene_changes, hygiene_queue, hygiene_runs restart identity")
    conn.commit()
    print(f"Archived {len(tasks)} tasks and {len(survivors)} merged contacts; cleared hygiene tables.\n"
          "Now run: python src/load_hubspot.py   (restores the original records and their mess)")


# ------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-slack", action="store_true")
    ap.add_argument("--max-changes", type=int, default=MAX_CHANGES)
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    hs = HubSpot(require_env("HUBSPOT_TOKEN"))
    with psycopg.connect(require_env("SUPABASE_DB_URL"), connect_timeout=15) as conn:
        if args.reset:
            return reset(hs, conn)
        today = date.today()
        print("Loading HubSpot + Supabase snapshot…")
        s = load_snapshot(hs, conn)
        rows = read_queue(conn)
        tasks = read_task_states(hs, rows)
        issues, pairs = find_issues(s, AS_OF), find_duplicates(s.contacts)
        plan = plan_sync(rows, tasks, issues, pairs, {c.sid for c in s.contacts})
        fixes = plan_fixes(s)
        print(f"  {len(s.contacts)} contacts · {len(s.companies)} companies · {len(s.deals)} deals")
        print(f"  plan: {len(fixes)} auto-fixes {dict(Counter(f.category for f in fixes))}, "
              f"{len(plan.create)} new review items, {len(plan.merge)} merges, "
              f"{len(plan.status_changes)} status changes, {plan.needs_decision} need a decision")

        brake = check_brake(fixes, s, args.max_changes)
        if brake:
            print(f"SAFETY BRAKE: {brake}. Nothing written.")
            if not args.dry_run:
                post_slack(f"🛑 *CRM hygiene safety brake*: {brake}. Nothing was written; check the data and rerun "
                           f"with a higher --max-changes if this is expected.", not args.no_slack)
            sys.exit(2)
        if args.dry_run:
            for f in fixes[:15]:
                print(f"    {f.category:<12} {f.sid:<10} {f.prop:<20} {f.before!r} -> {f.after!r}")
            print("  (dry run: nothing written)")
            return

        run_id = conn.execute("insert into hygiene_runs default values returning id").fetchone()[0]
        conn.commit()
        flagged_before = flagged_sids(fixes, issues, find_gaps(s), unfixable(s), pairs)
        quality_before = quality_score(s, flagged_before)

        merged = execute_merges(hs, conn, run_id, plan, s)
        for row, status in plan.status_changes:
            set_status(conn, row, status)
        conn.commit()
        if merged:  # merged contacts get new ids: look again before fixing and raising tasks
            s = load_snapshot(hs, conn)
            issues, pairs = find_issues(s, AS_OF), find_duplicates(s.contacts)
            rows = read_queue(conn)
            plan = plan_sync(rows, read_task_states(hs, rows), issues, pairs, {c.sid for c in s.contacts})
            for row, status in plan.status_changes:
                set_status(conn, row, status)
            fixes = plan_fixes(s)

        fixed = apply_fixes(hs, conn, run_id, fixes)
        conn.commit()
        created = create_tasks(hs, conn, run_id, plan.create, today + timedelta(days=7))
        conn.commit()

        gaps, unfix = find_gaps(s), unfixable(s)
        open_pairs = {r[0] for r in conn.execute(
            "select record_sid from hygiene_queue where issue_type = 'duplicate' and status = 'open'")}
        flagged_after = flagged_sids([], issues, gaps, unfix, []) | {x for k in open_pairs for x in k.split("|")}
        quality = quality_score(s, flagged_after)
        prev = conn.execute("select quality_score from hygiene_runs where id < %s and not braked and quality_score "
                            "is not null order by id desc limit 1", (run_id,)).fetchone()
        risk = pipeline_at_risk(s.deals, issues, s.deal_rep)
        queue_open = dict(conn.execute("select issue_type, count(*) from hygiene_queue where status = 'open' "
                                       "group by 1").fetchall())
        week = today - timedelta(days=today.weekday())
        text = render_digest({
            "week": f"{week:%b} {week.day}", "risk": risk, "queue_open": queue_open, "new_tasks": created,
            "resolved": sum(st == "resolved" for _, st in plan.status_changes), "reopened": plan.reopened,
            "needs_decision": plan.needs_decision, "merged": merged, "fixes": dict(fixed), "quality": quality,
            "quality_prev": float(prev[0]) if prev else quality_before,
            "gaps": {GAP_LABEL[k]: len(v) for k, v in gaps.items()},
        })
        print("\n" + text + "\n")
        post_slack(text, not args.no_slack)
        counts = {"fixes": dict(fixed), "tasks_created": created, "merged": merged, "quality_before": quality_before,
                  "flagged_before": len(flagged_before), "status_changes": dict(Counter(st for _, st in plan.status_changes))}
        conn.execute("update hygiene_runs set finished_at = now(), counts = %s, open_findings = %s, quality_score = %s, "
                     "pipeline_at_risk = %s, pipeline_open = %s where id = %s",
                     (json.dumps(counts), len(flagged_after), round(quality, 2), risk["at_risk"], risk["open_total"], run_id))
        conn.commit()
        print(f"Run {run_id} done: {sum(fixed.values())} fixes, {created} tasks, {merged} merges.")


if __name__ == "__main__":
    main()
