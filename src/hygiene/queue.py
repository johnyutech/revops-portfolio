"""The human review queue: HubSpot task payloads, reading a reviewer's decision, and planning
what to create, merge or close on each run (pure logic; the bot does the I/O)."""
from __future__ import annotations

import html
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone

from hygiene.checks import DupPair, Issue

TASK_CONTACT, TASK_COMPANY, TASK_DEAL = 204, 192, 216
ISSUE_TEXT = {
    "loss_reason": ("Closed Lost with no loss reason", "Fill in the loss reason so win/loss analysis can see it."),
    "no_amount": ("Open deal with no amount", "Add the expected amount so pipeline and forecast are not understated."),
    "stale": ("No activity in 30+ days", "Log the next step, or move the deal to Closed Lost."),
    "past_due": ("Close date in the past", "Update the close date, or close the deal."),
    "no_owner": ("Customer with no owner", "Assign an account owner so the renewal has someone on it."),
}
TERMINAL = {"merged", "kept", "rejected"}


@dataclass(frozen=True)
class QueueRow:
    record_sid: str
    issue_type: str
    task_id: str | None
    status: str


@dataclass(frozen=True)
class TaskState:
    status: str              # HubSpot hs_task_status, e.g. NOT_STARTED, COMPLETED
    decision: str | None     # MERGE | KEEP | None


@dataclass
class SyncPlan:
    create: list = field(default_factory=list)                 # Issue | DupPair, new or reopened rows
    merge: list[tuple[QueueRow, DupPair | None]] = field(default_factory=list)
    status_changes: list[tuple[QueueRow, str]] = field(default_factory=list)
    needs_decision: int = 0
    reopened: int = 0


def parse_decision(body_html: str | None) -> str | None:
    """MERGE / KEEP from the LAST line starting 'Decision:'; anything else is no decision."""
    if not body_html:
        return None
    text = re.sub(r"<\s*(br|/p|/div|/li)[^>]*>", "\n", body_html, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip().lower().startswith("decision:")]
    if not lines:
        return None
    word = lines[-1].split(":", 1)[1].strip().upper()
    return word if word in ("MERGE", "KEEP") else None


def _due_ms(due: date) -> int:
    return int(datetime.combine(due, time(17), tzinfo=timezone.utc).timestamp() * 1000)


def _assoc(hs_id: str, type_id: int) -> dict:
    return {"to": {"id": hs_id}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": type_id}]}


def _money(v) -> str:
    return f"${v:,.0f}" if v is not None else "no amount"


def deal_task(issues: list[Issue], due: date) -> dict:
    """One task per deal listing all of its issues."""
    first = issues[0]
    names = " + ".join(ISSUE_TEXT[i.issue_type][0].lower() for i in issues)
    d = first.detail
    body = [f"<p><b>{html.escape(first.label)}</b> · {_money(d.get('amount'))} · rep: {html.escape(first.rep or 'unknown')}</p>",
            f"<p>Close date: {d.get('close_date') or '—'} · last activity: {d.get('last_activity') or '—'}</p>"]
    body += [f"<p>• <b>{ISSUE_TEXT[i.issue_type][0]}</b>: {ISSUE_TEXT[i.issue_type][1]}</p>" for i in issues]
    body.append("<p>Mark this task complete once it is fixed. Found by the Routelark CRM hygiene bot.</p>")
    return {"properties": {"hs_task_subject": f"[Hygiene] {names[0].upper() + names[1:]} — {first.label} ({first.rep or 'no rep'})",
                           "hs_task_body": "".join(body), "hs_timestamp": _due_ms(due),
                           "hs_task_status": "NOT_STARTED", "hs_task_priority": "HIGH" if d.get("amount") else "MEDIUM"},
            "associations": [_assoc(first.hs_id, TASK_DEAL)]}


def company_task(issue: Issue, due: date) -> dict:
    title, what = ISSUE_TEXT[issue.issue_type]
    body = (f"<p><b>{html.escape(issue.label)}</b> is a {issue.detail.get('status', '')} customer with no account owner.</p>"
            f"<p>{what}</p><p>Mark this task complete once it is fixed. Found by the Routelark CRM hygiene bot.</p>")
    return {"properties": {"hs_task_subject": f"[Hygiene] {title} — {issue.label}", "hs_task_body": body,
                           "hs_timestamp": _due_ms(due), "hs_task_status": "NOT_STARTED", "hs_task_priority": "HIGH"},
            "associations": [_assoc(issue.hs_id, TASK_COMPANY)]}


def duplicate_task(pair: DupPair, due: date) -> dict:
    def who(c):
        name = html.escape(f"{c.first or ''} {c.last or ''}".strip() or c.sid)
        return f"{name} · {html.escape(c.email or 'no email')} · {html.escape(c.title or 'no title')} ({c.sid})"
    why = "same email address apart from case or a +alias" if pair.reason == "email" else \
        "same name (allowing nicknames) at the same company"
    s, l = pair.survivor, pair.loser
    body = (f"<p><b>Possible duplicate</b>: {why}.</p>"
            f"<p>Keep: {who(s)}</p><p>Merge into it: {who(l)}</p>"
            "<p>To merge, replace the blank on the last line with MERGE. If these are different people, write KEEP. "
            "The bot acts on its next run; completing the task without a decision does nothing. Merges can't be undone.</p>"
            "<p>Decision: ____</p>")
    label = f"{s.first or ''} {s.last or ''}".strip() or s.sid
    return {"properties": {"hs_task_subject": f"[Hygiene] Possible duplicate — {label}", "hs_task_body": body,
                           "hs_timestamp": _due_ms(due), "hs_task_status": "NOT_STARTED", "hs_task_priority": "MEDIUM"},
            "associations": [_assoc(s.hs_id, TASK_CONTACT), _assoc(l.hs_id, TASK_CONTACT)]}


def plan_sync(rows: list[QueueRow], tasks: dict[str, TaskState], issues: list[Issue],
              pairs: list[DupPair], existing_sids: set[str]) -> SyncPlan:
    plan = SyncPlan()
    current_issue = {(i.record_sid, i.issue_type): i for i in issues}
    current_pair = {frozenset(p.key.split("|")): p for p in pairs}
    rows_by_key = {(r.record_sid, r.issue_type): r for r in rows}
    dup_rows = {frozenset(r.record_sid.split("|")): r for r in rows if r.issue_type == "duplicate"}

    for r in rows:
        if r.status != "open":
            continue
        task = tasks.get(r.task_id) if r.task_id else None
        if r.task_id and task is None:
            plan.status_changes.append((r, "rejected"))           # task deleted in HubSpot
            continue
        if r.issue_type == "duplicate":
            sids = r.record_sid.split("|")
            both_exist = all(s in existing_sids for s in sids)
            decision = task.decision if task else None
            if decision == "MERGE":
                if both_exist:
                    plan.merge.append((r, current_pair.get(frozenset(sids))))
                else:
                    plan.status_changes.append((r, "no_longer_needed"))
            elif decision == "KEEP":
                plan.status_changes.append((r, "kept"))
            elif not both_exist:
                plan.status_changes.append((r, "no_longer_needed"))
            elif task and task.status == "COMPLETED":
                plan.needs_decision += 1
        else:
            if task and task.status == "COMPLETED":
                plan.status_changes.append((r, "resolved"))
            elif (r.record_sid, r.issue_type) not in current_issue:
                plan.status_changes.append((r, "no_longer_needed"))

    for key, issue in current_issue.items():
        row = rows_by_key.get(key)
        if row is None or row.status == "no_longer_needed":
            plan.create.append(issue)
        elif row.status == "resolved":
            plan.reopened += 1
    for sids, pair in current_pair.items():
        row = dup_rows.get(sids)
        if row is None or row.status == "no_longer_needed":
            plan.create.append(pair)
    return plan


def group_deal_issues(issues: list[Issue]) -> dict[str, list[Issue]]:
    out: dict[str, list[Issue]] = defaultdict(list)
    for i in issues:
        out[i.record_sid].append(i)
    return out
