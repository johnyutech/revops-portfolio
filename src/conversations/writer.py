"""The writing brief for one conversation. The spec decides the facts; the brief tells the writer (a Claude Code
subagent) to include exactly those and nothing that would change the answer key."""
from __future__ import annotations

from conversations.taxonomy import CONTROL_FEATURE, INTEGRATION, MISSING_FEATURE, OFFLINE_SYNC, PRICE

SYSTEM = """You write realistic synthetic business conversations for a portfolio project about a fictional
B2B SaaS company. Routelark sells field-service scheduling and dispatch software: a drag-and-drop Dispatch
Board, a technician Mobile App (job details, photos, signatures, offline mode), and Route Optimization.
Tiers: Starter $40/seat/month, Growth $55 (adds Route Optimization and QuickBooks/NetSuite integrations),
Scale $70 (adds SSO, API, custom reporting, named CSM). Annual contracts.

Rules:
- Every person and company is fictional. Never name a real software vendor, except QuickBooks and NetSuite
  as integration targets. The only competitors that may appear are the ones the brief names.
- Plain text only. Speaker-labelled turns for calls ("Name (Company): ..."). For ticket threads, one block
  per message headed "From: Name (Company) | YYYY-MM-DD HH:MM".
- Make it sound like real people: interruptions, small talk, filler, specifics about technicians, jobs,
  trucks and customers. No narrator, no headings, no summary at the end.
- Include every planted fact in the brief so a careful reader can find it, but say it naturally.
- Do not add objections, competitors, risks or product complaints the brief does not list. Small talk
  and neutral product questions are fine."""

OBJECTION_TEXT = {
    PRICE: "price: the per-seat cost or total is more than they expected or budgeted",
    INTEGRATION: "integration effort: worry about the work to connect Routelark to their QuickBooks or NetSuite setup",
    MISSING_FEATURE: "missing feature: Routelark has no customer-facing SMS arrival-time (ETA) texts to end customers",
    "timing_budget": "timing/budget: the budget or timing isn't there this quarter or year",
    "change_management": "change management: worry that dispatchers and technicians won't switch from how they work today",
    "security_compliance": "security/compliance review concerns",
}
FEEDBACK_TEXT = {
    OFFLINE_SYNC: "the technician mobile app loses or fails to sync jobs/photos/signatures when techs work offline "
                  "(basements, rural sites) and the data only appears hours later or not at all",
    CONTROL_FEATURE: "a request for a technician time-off/PTO calendar inside the Dispatch Board",
    "integrations": "QuickBooks or NetSuite sync errors (invoices or customers not syncing)",
    "reporting": "reporting is too limited to show job completion and first-time-fix rates",
    "route_optimization": "route optimization suggestions that dispatchers override because they ignore job skills",
    "sms_eta_notifications": "a wish for customer-facing SMS arrival-time texts",
}
SIGNAL_TEXT = {
    "champion_leaving": "their internal champion (the person who chose Routelark) mentions they are leaving the company "
                        "or changing roles soon, and is unsure who will own Routelark",
    "budget_freeze": "finance has frozen or is cutting software spend and every renewal is being re-justified",
    "evaluating_competitor": "they are evaluating a competitor ahead of the renewal",
    "low_adoption": "dispatchers or technicians have stopped using parts of the product and gone back to old habits",
    "unresolved_product_issue": "a product problem they have raised before is still not fixed",
    "executive_escalation": "a senior executive is now involved and unhappy",
}
SENTIMENT_TEXT = {"positive": "friendly and upbeat", "neutral": "businesslike, mixed", "negative": "frustrated or disappointed"}


def _people(s: dict) -> str:
    rl = s.get("rep") or s.get("csm")
    role = "Account Executive" if s["kind"] == "sales_call" else "Customer Success Manager"
    lines = [f"- {rl}, {role}, Routelark"]
    lines += [f"- {p['name']}, {p['title']}, {s['company']}" for p in s["customer_people"]]
    if s["kind"] == "support_ticket":
        lines.append("- a Routelark support engineer (invent a name)")
    return "\n".join(lines)


def brief(s: dict) -> str:
    out = [f"Company: {s['company']} ({s['industry']}, {s['segment']}, {s['tier']} tier)", f"Date: {s['occurred_at']}",
           "People:\n" + _people(s)]
    if s["kind"] == "sales_call":
        out.append(f"Format: a recorded {s['call_type']} sales call, about {s['target_words']} words.")
        out.append(f"Deal: {s['deal_name']}" + (f", about ${s['amount']:,.0f} a year" if s.get("amount") else ""))
        if s["warm_partner_intro"]:
            out.append("Tone: this deal came through a trusted partner (a field-service consultant). The customer "
                       "mentions the partner by first name, trusts the recommendation, and the call is warmer than a cold deal.")
        if s["outcome"] == "won":
            out.append("Where it ends: the customer is clearly ready to sign by the end of the call.")
        elif s["outcome"] == "lost":
            out.append(_loss_text(s))
        else:
            out.append("Where it ends: still open, no decision yet.")
        out.append("Decision maker: " + ("the customer names who signs off and confirms they are involved."
                                         if s["decision_maker_identified"] else "it stays unclear who makes the final decision."))
        out.append("Budget: " + ("the customer states a budget figure or range." if s["budget_stated"] else "no budget is discussed."))
        out.append("Timeline: " + ("the customer states when they want to go live or decide." if s["timeline_stated"]
                                   else "no timeline is given."))
    else:
        fmt = (f"an email support ticket thread about \"{s['ticket_subject']}\" (ticket {s['ticket_id']}), 5-9 messages"
               if s["kind"] == "support_ticket" else "a recorded customer success check-in call")
        out.append(f"Format: {fmt}, about {s['target_words']} words.")
        out.append(f"Account: {s['seats']} technician seats, ${s['arr']:,.0f} ARR, renews {s['renewal_date']}.")
        out.append(_scenario_text(s))
    objs = [o for o in s["objections"]]
    if objs:
        out.append("Objections the customer raises:\n" + "\n".join(
            f"- {OBJECTION_TEXT[o['category']]}" + (" (Routelark answers it and the customer is satisfied)" if o["resolved"]
                                                     else " (still unresolved at the end)") for o in objs))
    else:
        out.append("Objections: none of substance.")
    comps = s.get("competitors", [])
    if comps:
        out.append("Competitors:\n" + "\n".join(f"- {_competitor_text(c)}" for c in comps))
    else:
        out.append("Competitors: none are mentioned.")
    if s.get("feedback"):
        out.append("Product feedback the customer gives:\n" + "\n".join(f"- {FEEDBACK_TEXT[f]}" for f in s["feedback"]))
    if s.get("risk_signals"):
        out.append("Signals that come through:\n" + "\n".join(f"- {SIGNAL_TEXT[r]}" for r in s["risk_signals"]))
    if s.get("expansion_signal"):
        out.append("Expansion: they mention opening new locations or hiring more technicians and ask about adding seats.")
    if s["next_steps"]:
        out.append("Next steps agreed near the end (say who owns each; give the date only where one is listed):\n" + "\n".join(
            f"- {n['action']} (owner: {n['owner']}" + (f", by {n['due_date']})" if n["due_date"] else ")") for n in s["next_steps"]))
    else:
        out.append("Next steps: none agreed.")
    out.append(f"Overall customer tone: {SENTIMENT_TEXT[s['sentiment']]}.")
    if s.get("include_contact_details"):
        out.append("Somewhere, someone reads out a direct phone number (use 555-01xx numbers) or an email address "
                   f"at {s['company'].split()[0].lower()}.example.com.")
    return "\n\n".join(out)


def _loss_text(s: dict) -> str:
    d = s["loss_driver"]
    why = {
        PRICE: "the price gap is the deal-breaker; they cannot get the cost approved",
        INTEGRATION: "the QuickBooks/NetSuite integration work is the deal-breaker; their small finance/IT team can't take it on"
                     + (" (price is mentioned once in passing, but it is clearly not the real issue)" if s["mislabeled"] else ""),
        MISSING_FEATURE: "the missing customer-facing SMS arrival-time texts are the deal-breaker",
        "competitor": "they are going with the competitor named below",
        "no_decision": "they decide to stay with their current spreadsheets/whiteboard process for now",
        "timing_budget": "the budget or timing has fallen through this year",
        "champion_left": "their internal champion is leaving the company, and the project stalls without them",
    }[d]
    return f"Where it ends: the deal is clearly going to be lost: {why}. The call should make the reason plain."


def _scenario_text(s: dict) -> str:
    return {
        "pre_churn": "Situation: the customer is unhappy and their usage has dropped; the conversation should make it "
                     "plausible they will not renew, though nobody says so outright.",
        "sliding": "Situation: usage has been dropping for three months; the customer is frustrated and noncommittal about the renewal.",
        "hidden_risk": "Situation: product usage is healthy and the customer likes the product, but the signal below puts "
                       "the renewal at risk. Keep the tone friendly; the risk is in what they say, not how they say it.",
        "expansion": "Situation: a happy, growing customer.",
        "angry_not_at_risk": "Situation: the customer is angry about an outage that hit their technicians this morning, but by "
                             "the end support has fixed it, the customer calms down, and they say they are committed to "
                             "Routelark long term (e.g. just renewed or rolling it out to more crews).",
        "healthy": "Situation: a routine, healthy account.",
    }[s["scenario"]]


def _competitor_text(c: dict) -> str:
    if c["context"] == "former":
        return f"{c['name']}: a tool they USED years ago and left; they mention it only as past history, it is not in the running now"
    if c["context"] == "incumbent":
        return f"{c['name']}: the tool they use TODAY, which they want to replace; they are not considering staying on it"
    return f"{c['name']}: a competitor they are actively evaluating alongside Routelark right now"
