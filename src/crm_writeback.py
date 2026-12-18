"""Week 5 step 3: put the conversation insights where reps and CSMs work, in HubSpot.

- Deals get rl_ai_primary_objection, rl_ai_competitor, rl_ai_sentiment and rl_ai_summary; companies get
  rl_ai_churn_risk and rl_ai_summary. Each record also gets rl_ai_source (which conversation, model and date).
- AI values only go in rl_ai_* properties in their own "AI conversation insights" group, never in a field a rep owns.
  If a person has since edited one in HubSpot, the bot leaves it alone.
- Judgment calls (objection, competitor, churn risk) with confidence below 0.6 go to an [AI review] task instead.
- A task per agreed next step, only for open deals and active customers with a conversation in the last 45 days,
  capped at 25 open AI tasks in total.
- For each active, high-risk account: a drafted (not sent) CSM follow-up email, attached as a note.
- Re-runnable: properties are compared before writing, and every task/note is keyed in crm_actions, so a re-run
  updates instead of duplicating. Every property write is logged with before/after in crm_writeback_log.

Usage:
    python src/crm_writeback.py --dry-run   # print the plan, write nothing
    python src/crm_writeback.py
"""
from __future__ import annotations

import argparse
import html
from collections import Counter
from datetime import date

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from config import AS_OF, MIGRATIONS_DIR, require_env
from conversations.writeback import (COMPANY_PROPS, DEAL_PROPS, MAX_AI_TASKS, due_date, follow_up_email,
                                     is_human_edit, needs_follow_up_note, note_html, plan_record, source_tag,
                                     task_eligible)
from hubspot import HubSpot, HubSpotError
from hygiene.queue import TASK_COMPANY, TASK_DEAL, _assoc, _due_ms

GROUP = ("rl_ai_insights", "AI conversation insights")
NOTE_COMPANY = 190


# --------------------------------------------------------------------------- properties
def ensure_properties(hs: HubSpot, dry: bool) -> dict[str, set[str]]:
    """Create the group and rl_ai_* properties if missing. Returns the properties available per object."""
    ok: dict[str, set[str]] = {}
    for obj, props in (("deals", DEAL_PROPS), ("companies", COMPANY_PROPS)):
        ok[obj] = set()
        existing = {p["name"] for p in hs.request("GET", f"/crm/v3/properties/{obj}")["results"]}
        if dry:
            ok[obj] = set(props)
            continue
        try:
            hs.request("POST", f"/crm/v3/properties/{obj}/groups", json={"name": GROUP[0], "label": GROUP[1]})
        except HubSpotError as e:
            if "409" not in str(e) and "already exists" not in str(e).lower():
                print(f"  could not create the property group on {obj}: {str(e)[:120]}")
        for name, (label, type_, field, options) in props.items():
            if name in existing:
                ok[obj].add(name)
                continue
            body = {"name": name, "label": label, "type": type_, "fieldType": field, "groupName": GROUP[0],
                    "description": "Written by the Week 5 conversation-insights bot. Edit it and the bot won't overwrite it."}
            if options:
                body["options"] = [{"label": o.replace("_", " ").capitalize() if o.islower() else o, "value": o,
                                    "displayOrder": k} for k, o in enumerate(options)]
            try:
                hs.request("POST", f"/crm/v3/properties/{obj}", json=body)
                ok[obj].add(name)
                print(f"  created {obj}.{name}")
            except HubSpotError as e:   # e.g. the portal's property limit: skip it, never fall back to a rep's field
                print(f"  SKIPPED {obj}.{name}: HubSpot refused ({str(e)[:120]})")
    return ok


def current_values(hs: HubSpot, obj: str, ids: list[str], props: list[str]) -> dict[str, dict]:
    """{hs_id: {prop: (value, history)}}."""
    out = {}
    for k in range(0, len(ids), 50):
        body = {"properties": props, "propertiesWithHistory": props, "inputs": [{"id": i} for i in ids[k:k + 50]]}
        for r in hs.request("POST", f"/crm/v3/objects/{obj}/batch/read", json=body).get("results", []):
            hist = r.get("propertiesWithHistory", {})
            out[r["id"]] = {p: (r["properties"].get(p), hist.get(p, [])) for p in props}
    return out


# --------------------------------------------------------------------------- main flow
def latest_per_record(convs: list[dict]) -> tuple[dict, dict]:
    deals, companies = {}, {}
    for c in sorted(convs, key=lambda c: (c["occurred_at"], c["conversation_id"])):
        if c["kind"] == "sales_call":
            deals[c["opportunity_id"]] = c
        else:
            companies[c["account_id"]] = c
    return deals, companies


def write_properties(hs, conn, plans, available, dry: bool) -> Counter:
    stats = Counter()
    for obj in ("deals", "companies"):
        mine = [p for p in plans if p.obj == obj]
        ids = hs.batch_read_ids(obj, [p.sid for p in mine]) if mine else {}
        props = sorted(available[obj])
        current = current_values(hs, obj, list(ids.values()), props) if ids and not dry else {}
        updates = []
        for p in mine:
            hs_id = ids.get(p.sid)
            if not hs_id:
                stats["record not in HubSpot"] += 1
                continue
            change = {}
            for prop, value in p.values.items():
                if prop not in available[obj]:
                    continue
                before, hist = current.get(hs_id, {}).get(prop, (None, []))
                if str(before or "") == str(value):
                    stats["unchanged"] += 1
                    continue
                if is_human_edit(hist):
                    stats["kept a person's edit"] += 1
                    outcome = "skipped_human_edit"
                else:
                    change[prop] = value
                    outcome = "written"
                    stats[f"{obj} values written"] += 1
                if not dry:
                    conn.execute("insert into crm_writeback_log (object, record_sid, hs_id, property, before, after, outcome) "
                                 "values (%s, %s, %s, %s, %s, %s, %s)", (obj, p.sid, hs_id, prop, before, str(value), outcome))
            if change:
                updates.append((hs_id, change))
            p.hs_id = hs_id
        if updates and not dry:
            hs.batch_update(obj, updates)
        stats[f"{obj} updated"] += len(updates)
    return stats


def create_once(hs, conn, key: str, conv_id: str, obj: str, payload: dict, detail: dict, dry: bool) -> bool:
    if conn.execute("select 1 from crm_actions where action_key = %s", (key,)).fetchone():
        return False
    if dry:
        return True
    hs_id = hs.request("POST", f"/crm/v3/objects/{obj}", json=payload)["id"]
    conn.execute("insert into crm_actions (action_key, conversation_id, object, hs_id, detail) values (%s, %s, %s, %s, %s)",
                 (key, conv_id, obj, hs_id, Jsonb(detail)))
    conn.commit()   # a crash later in the run must not lose the record that this was created
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    args = ap.parse_args()
    dry, today = args.dry_run, date.today()
    hs = HubSpot(require_env("HUBSPOT_TOKEN"))
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row, connect_timeout=15) as conn:
        conn.execute((MIGRATIONS_DIR / "0005_conversations.sql").read_text())
        convs = conn.execute("select * from v_conversation_insights").fetchall()
        if not convs:
            raise SystemExit("No extracted conversations yet: run src/extract_insights.py first.")
        available = ensure_properties(hs, dry)
        deals, companies = latest_per_record(convs)
        plans = [plan_record("deals", sid, c["conversation_id"], c["insight"],
                             source_tag(c["conversation_id"], c["model"], c["prompt_version"], today)) for sid, c in deals.items()]
        plans += [plan_record("companies", sid, c["conversation_id"], c["insight"],
                              source_tag(c["conversation_id"], c["model"], c["prompt_version"], today)) for sid, c in companies.items()]
        stats = write_properties(hs, conn, plans, available, dry)
        hs_ids = {(p.obj, p.sid): p.hs_id for p in plans}
        conv_by_id = {c["conversation_id"]: c for c in convs}

        # review tasks for low-confidence judgment calls
        for p in plans:
            if not p.review or not hs_ids[(p.obj, p.sid)]:
                continue
            c = conv_by_id[p.conversation_id]
            body = (f"<p>The AI wasn't confident enough to set {', '.join(p.review)} on this record "
                    f"(confidence {c['confidence']}). Read <b>{p.conversation_id}</b> ({html.escape(c['title'])}) and set it yourself.</p>"
                    f"<p>AI summary: {html.escape(c['insight']['summary'])}</p>")
            payload = {"properties": {"hs_task_subject": f"[AI review] Check {', '.join(p.review)} — {c['account_name']}",
                                      "hs_task_body": body, "hs_timestamp": _due_ms(AS_OF), "hs_task_status": "NOT_STARTED",
                                      "hs_task_priority": "MEDIUM"},
                       "associations": [_assoc(hs_ids[(p.obj, p.sid)], TASK_DEAL if p.obj == "deals" else TASK_COMPANY)]}
            stats["review tasks"] += create_once(hs, conn, f"{p.conversation_id}|review", p.conversation_id, "tasks",
                                                 payload, {"fields": p.review}, dry)

        # next-step tasks
        # MAX_AI_TASKS is a ceiling on open AI next-step tasks, not a batch size: re-runs don't add more.
        made = conn.execute("select count(*) as n from crm_actions where action_key like %s", ("%|task|%",)).fetchone()["n"]
        for c in sorted(convs, key=lambda c: c["occurred_at"], reverse=True):
            if not task_eligible(c, AS_OF):
                stats["next steps skipped (closed deal, churned or older than 45 days)"] += len(c["insight"]["next_steps"])
                continue
            target = hs_ids.get(("deals", c["opportunity_id"])) if c["kind"] == "sales_call" else hs_ids.get(("companies", c["account_id"]))
            if not target:
                continue
            for k, step in enumerate(c["insight"]["next_steps"]):
                key = f"{c['conversation_id']}|task|{k}"
                exists = conn.execute("select 1 from crm_actions where action_key = %s", (key,)).fetchone()
                if made >= MAX_AI_TASKS and not exists:
                    stats[f"next steps over the {MAX_AI_TASKS}-task cap (newest first)"] += 1
                    continue
                due = due_date(step, c["occurred_at"], AS_OF)
                owner = step.get("owner") or "unassigned"
                body = (f"<p><b>{html.escape(step['action'])}</b></p><p>Owner: {html.escape(owner)} · due {due:%b %-d, %Y}"
                        f"{'' if step.get('due_date') else ' (no date was agreed; set to a week after the call)'}</p>"
                        f"<p>Agreed on {c['occurred_at']:%b %-d} ({html.escape(c['title'])}, {c['conversation_id']}). "
                        f"Created by the conversation-insights bot.</p>")
                payload = {"properties": {"hs_task_subject": f"[AI next step] {step['action']} — {c['account_name']} ({owner})",
                                          "hs_task_body": body, "hs_timestamp": _due_ms(due), "hs_task_status": "NOT_STARTED",
                                          "hs_task_priority": "MEDIUM"},
                           "associations": [_assoc(target, TASK_DEAL if c["kind"] == "sales_call" else TASK_COMPANY)]}
                if create_once(hs, conn, key, c["conversation_id"], "tasks", payload, step, dry):
                    made += 1
                    stats["next-step tasks created"] += 1
                else:
                    stats["next-step tasks already exist"] += 1

        # drafted follow-ups for high-risk accounts
        for acc_id, c in companies.items():
            if not needs_follow_up_note(c) or not hs_ids.get(("companies", acc_id)):
                continue
            tickets = conn.execute("""select id, subject, created_at from support_tickets where account_id = %s
                                      and created_at >= %s::date - 120 order by created_at desc""", (acc_id, AS_OF)).fetchall()
            u = conn.execute("""select active_users from product_usage_monthly where account_id = %s
                                order by month desc limit 4""", (acc_id,)).fetchall()
            usage = (u[0]["active_users"], u[-1]["active_users"]) if len(u) == 4 else None
            who = conn.execute("""select t.full_name as csm from accounts a left join team_members t on t.id = a.csm_id
                                  where a.id = %s""", (acc_id,)).fetchone()
            people = [p for p in c["insight"]["next_steps"] if p.get("owner")]
            contact = conn.execute("""select first_name || ' ' || last_name as name from contacts where account_id = %s
                                      order by id limit 1""", (acc_id,)).fetchone()
            draft = follow_up_email(c, c["insight"], contact["name"] if contact else "", who["csm"] or "Your CSM", tickets, usage)
            payload = {"properties": {"hs_timestamp": _due_ms(AS_OF),
                                      "hs_note_body": note_html(draft, c["conversation_id"], c["insight"]["churn_risk_reason"])},
                       "associations": [_assoc(hs_ids[("companies", acc_id)], NOTE_COMPANY)]}
            if create_once(hs, conn, f"{c['conversation_id']}|note", c["conversation_id"], "notes", payload,
                           {"draft": draft, "next_step_owners": [p["owner"] for p in people]}, dry):
                stats["follow-up drafts attached"] += 1
                if dry and stats["follow-up drafts attached"] == 1:
                    print("\nExample draft:\n" + draft + "\n")
            else:
                stats["follow-up drafts already attached"] += 1
        if dry:
            conn.rollback()
    print(("DRY RUN, nothing written. " if dry else "") + "Write-back: " +
          "; ".join(f"{k}: {v}" for k, v in stats.items()))


if __name__ == "__main__":
    main()
