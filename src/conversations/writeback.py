"""Pure decisions for the HubSpot write-back (unit tested): which AI values go on which record, which next
steps become tasks, and the text of the CSM follow-up draft. No API calls here."""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from datetime import date, timedelta

MIN_CONFIDENCE = 0.6        # below this, a person reviews the AI's call instead of it landing on the record
TASK_WINDOW_DAYS = 45       # next steps from conversations older than this are history, not work
MAX_AI_TASKS = 25
DEFAULT_DUE_DAYS = 7

DEAL_PROPS = {  # name: (label, type, fieldType, options)
    "rl_ai_primary_objection": ("AI: primary objection", "enumeration", "select",
                                ["price", "integration_effort", "missing_feature", "timing_budget",
                                 "security_compliance", "change_management", "other", "none"]),
    "rl_ai_competitor": ("AI: competitor in the deal", "enumeration", "select", ["Truvane", "Crewmetric", "Other", "None"]),
    "rl_ai_sentiment": ("AI: customer sentiment (-1 to 1)", "number", "number", None),
    "rl_ai_summary": ("AI: last conversation summary", "string", "textarea", None),
    "rl_ai_source": ("AI: source (conversation, model, date)", "string", "text", None),
}
COMPANY_PROPS = {
    "rl_ai_churn_risk": ("AI: churn risk from conversations", "enumeration", "select", ["low", "medium", "high"]),
    "rl_ai_summary": DEAL_PROPS["rl_ai_summary"],
    "rl_ai_source": DEAL_PROPS["rl_ai_source"],
}
GATED = {"rl_ai_primary_objection", "rl_ai_competitor", "rl_ai_churn_risk"}   # judgment calls: confidence-gated


@dataclass
class RecordPlan:
    obj: str                     # deals | companies
    sid: str                     # supabase_id
    conversation_id: str
    values: dict = field(default_factory=dict)       # property -> value to write
    review: list[str] = field(default_factory=list)  # gated properties held back for a person
    hs_id: str | None = None


def source_tag(conv_id: str, model: str, prompt_version: str, today: date) -> str:
    return f"{conv_id} · {model} · prompt {prompt_version} · {today.isoformat()}"


def deal_values(ins: dict) -> dict:
    live = [c["name"] for c in ins["competitors_mentioned"] if c["context"] == "evaluating"]
    comp = "None" if not live else live[0] if live[0] in ("Truvane", "Crewmetric") else "Other"
    objs = [o for o in ins["objections"] if not o["resolved"]] or ins["objections"]
    return {"rl_ai_primary_objection": objs[0]["category"] if objs else "none", "rl_ai_competitor": comp,
            "rl_ai_sentiment": f"{ins['sentiment']:.2f}", "rl_ai_summary": ins["summary"]}


def company_values(ins: dict) -> dict:
    return {"rl_ai_churn_risk": ins["churn_risk"], "rl_ai_summary": ins["summary"]}


def plan_record(obj: str, sid: str, conv_id: str, ins: dict, source: str) -> RecordPlan:
    vals = deal_values(ins) if obj == "deals" else company_values(ins)
    plan = RecordPlan(obj, sid, conv_id)
    for k, v in vals.items():
        if k in GATED and ins["confidence"] < MIN_CONFIDENCE:
            plan.review.append(k)
        else:
            plan.values[k] = v
    plan.values["rl_ai_source"] = source
    return plan


def is_human_edit(history: list[dict]) -> bool:
    """True when a person set the property's current value in HubSpot (latest version came from the UI)."""
    return bool(history) and history[0].get("sourceType") in ("CRM_UI", "MOBILE_IOS", "MOBILE_ANDROID")


def task_eligible(conv: dict, as_of: date) -> bool:
    """Open deals and active customers only, from recent conversations: next steps from closed deals or old
    calls are history, and turning them into overdue tasks is exactly the CRM noise Week 3 cleans up."""
    recent = conv["occurred_at"] >= as_of - timedelta(days=TASK_WINDOW_DAYS)
    if conv["kind"] == "sales_call":
        return recent and not conv["is_closed"]
    return recent and conv["account_status"] == "active"


def due_date(step: dict, conv_date: date, as_of: date) -> date:
    stated = date.fromisoformat(step["due_date"]) if step.get("due_date") else None
    return max(stated or conv_date + timedelta(days=DEFAULT_DUE_DAYS), as_of)


def needs_follow_up_note(conv: dict) -> bool:
    return conv["kind"] != "sales_call" and conv["churn_risk"] == "high" and conv["account_status"] == "active"


# How a CSM would name each problem back to the customer: (subject, "I heard that ..." clause).
THEME_PHRASES = {
    "offline_sync": ("offline sync in the mobile app", "work your techs complete offline isn't syncing reliably"),
    "integrations": ("the QuickBooks/NetSuite sync", "the accounting sync is creating extra work for your office"),
    "sms_eta_notifications": ("customer ETA texts", "your customers need ETA texts we don't send yet"),
    "reporting": ("reporting", "the reports aren't giving you what you need"),
    "route_optimization": ("route planning", "route planning isn't saving the time it should"),
    "billing": ("billing", "billing has been a headache"),
}


def follow_up_email(conv: dict, ins: dict, contact: str, csm: str, tickets: list[dict],
                    usage: tuple[int, int] | None) -> str:
    """A draft for the CSM to edit and send. Built only from facts in the CRM and the conversation."""
    first = contact.split()[0] if contact else "there"
    themes = [f["theme"] for f in ins["product_feedback"] if f["theme"] in THEME_PHRASES]
    subject, heard = THEME_PHRASES[themes[0]] if themes else ("our conversation", "things haven't been working the way you need")
    lines = [f"Subject: Following up on {subject}", "", f"Hi {first},", "",
             f"Thanks for the candid conversation on {conv['occurred_at']:%B %-d}. I heard that {heard}, "
             "and I don't want that to keep costing your team time."]
    if tickets:
        lines += ["", "Your recent tickets, so we're looking at the same list:"]
        lines += [f"- {t['subject']} (ticket {t['id']}, opened {t['created_at']:%b %-d})" for t in tickets[:3]]
    if usage and usage[1] and usage[0] < usage[1]:
        lines += ["", f"I can also see active technicians in Routelark went from {usage[1]} to {usage[0]} over the last quarter. "
                      "That usually means crews are going back to workarounds, so fixing this comes first."]
    lines += ["", f"Your renewal is on {conv['renewal_date']:%B %-d, %Y}. Before then I'd like to book 30 minutes with you "
                  "and our product lead to walk through the fix and a timeline you can hold us to. Does Tuesday or Thursday "
                  "next week work?", "", "Best,", csm]
    return "\n".join(lines)


def note_html(draft: str, conv_id: str, reason: str) -> str:
    body = "<br>".join(html.escape(l) for l in draft.splitlines())
    return (f"<p><b>[AI draft — not sent]</b> CSM follow-up for a high churn-risk account. Review, edit and send it "
            f"yourself.</p><p>Why: {html.escape(reason or '')} (from {conv_id})</p><hr><p>{body}</p>")
