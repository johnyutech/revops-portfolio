"""Push a subset of the Routelark data to HubSpot (free CRM), with associations.

What goes over (see data/hubspot_subset.csv): every account as a company, ~500
contacts, every opportunity as a deal, ~300 tickets. Product usage stays in Supabase.

HubSpot sets createdate itself (it is read-only on upsert), so each record's
original created date goes in its description; Supabase keeps the exact values.

Re-runnable: every record carries a unique `supabase_id` property and is written
with batch *upsert* keyed on it, so a second run updates records instead of
duplicating them. Associations are idempotent.

Usage:
    python src/load_hubspot.py            # push to HubSpot
    python src/load_hubspot.py --dry-run  # build and summarize payloads without calling the API
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import datetime

from config import DATA_DIR, require_env
from hubspot import HubSpot

OPEN_STAGES = ["Prospecting", "Discovery", "Demo", "Proposal", "Negotiation"]
TICKET_CATEGORY = {"Bug": "PRODUCT_ISSUE", "Outage": "PRODUCT_ISSUE", "Integration": "PRODUCT_ISSUE",
                   "Billing": "BILLING_ISSUE", "Feature Request": "FEATURE_REQUEST", "How-To": "GENERAL_INQUIRY"}
COMPANY_LIFECYCLE = {"active": "customer", "churned": "other", "prospect": "lead"}

# Required: the link back to Supabase. Optional: nice-to-have fields; free portals
# cap custom properties, so these are skipped (and kept in `description`) if refused.
REQUIRED_PROPS = {obj: ("supabase_id", "Supabase ID") for obj in ("companies", "contacts", "deals", "tickets")}
OPTIONAL_PROPS = [
    ("companies", "rl_segment", "Sales Segment", "string", "text"),
    ("deals", "rl_lead_source", "Deal Source", "string", "text"),
    ("contacts", "rl_lead_source", "Lead Source (Routelark)", "string", "text"),
    ("deals", "rl_segment", "Sales Segment", "string", "text"),
    ("deals", "rl_last_activity_date", "Last Activity Date (Routelark)", "date", "date"),
    ("tickets", "rl_csat", "CSAT Score", "number", "number"),
]


def read(table: str) -> list[dict]:
    with (DATA_DIR / f"{table}.csv").open() as f:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(f)]


def iso_ts(value: str) -> str:
    """CSV timestamp or date -> ISO 8601 UTC string HubSpot accepts for datetime properties."""
    if len(value) == 10:
        return f"{value}T12:00:00Z"
    return datetime.fromisoformat(value.replace("+00", "+00:00")).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean(props: dict) -> dict:
    return {k: v for k, v in props.items() if v is not None}


def build_payloads(stage_map: dict, ticket_stages: dict, optional: set, ticket_options: dict) -> dict:
    team = {t["id"]: t["full_name"] for t in read("team_members")}
    subset = {"company": set(), "contact": set(), "deal": set(), "ticket": set()}
    for row in read("hubspot_subset"):
        subset[row["object_type"]].add(row["supabase_id"])

    companies = []
    for a in read("accounts"):
        if a["id"] not in subset["company"]:
            continue
        desc = (f"Segment: {a['segment']} | Status: {a['status']} | Industry: {a['industry'] or 'unknown'} | "
                f"Created: {a['created_at']} | "
                f"AE: {team.get(a['owner_id'], 'unassigned')}")
        if a["status"] != "prospect":
            desc += (f" | CSM: {team.get(a['csm_id'])} | Tier: {a['tier']} | ARR: ${float(a['arr']):,.0f} | "
                     f"Seats: {a['seats_purchased']} | Contract start: {a['contract_start']} | "
                     f"Renewal: {a['renewal_date']}" + (f" | Churned: {a['churn_date']}" if a["churn_date"] else ""))
        companies.append((a["id"], clean({
            "name": a["name"], "domain": a["domain"], "numberofemployees": a["employee_count"],
            "state": a["state"], "lifecyclestage": COMPANY_LIFECYCLE[a["status"]], "description": desc,
            "rl_segment": a["segment"] if ("companies", "rl_segment") in optional else None,
        })))

    contacts, contact_rows = [], {}
    for c in read("contacts"):
        if c["id"] not in subset["contact"]:
            continue
        contact_rows[c["id"]] = c
        contacts.append((c["id"], clean({
            "email": c["email"].strip() if c["email"] else None, "firstname": c["first_name"],
            "lastname": c["last_name"], "jobtitle": c["title"], "company": c["company_name"],
            "website": c["company_domain"], "state": c["state"], "lifecyclestage": c["lifecycle_stage"],
            "rl_lead_source": c["lead_source"] if ("contacts", "rl_lead_source") in optional else None,
        })))

    deals, deal_rows = [], {}
    for o in read("opportunities"):
        if o["id"] not in subset["deal"]:
            continue
        deal_rows[o["id"]] = o
        desc = (f"Segment: {o['segment']} | Source: {o['source']} | Tier: {o['tier']} | "
                f"AE: {team[o['owner_id']]} | Created: {o['created_date']} | Last activity: {o['last_activity_date']}")
        deals.append((o["id"], clean({
            "dealname": o["name"], "amount": o["amount"], "pipeline": stage_map["pipeline"],
            "dealstage": stage_map[o["stage"]], "closedate": iso_ts(o["close_date"]),
            "dealtype": "newbusiness",
            "closed_lost_reason": o["loss_reason"], "description": desc,
            "rl_lead_source": o["source"] if ("deals", "rl_lead_source") in optional else None,
            "rl_segment": o["segment"] if ("deals", "rl_segment") in optional else None,
            "rl_last_activity_date": o["last_activity_date"] if ("deals", "rl_last_activity_date") in optional else None,
        })))

    tickets, ticket_rows = [], {}
    for t in read("support_tickets"):
        if t["id"] not in subset["ticket"]:
            continue
        ticket_rows[t["id"]] = t
        resolved = t["resolved_at"]
        content = (f"Category: {t['category']} | Priority: {t['priority']} | Opened: {iso_ts(t['created_at'])} | "
                   f"Resolved: {iso_ts(resolved) if resolved else 'open'} | CSAT: {t['csat'] or 'n/a'}")
        priority = t["priority"].upper()
        category = TICKET_CATEGORY[t["category"]]
        tickets.append((t["id"], clean({
            "subject": t["subject"], "content": content, "hs_pipeline": ticket_stages["pipeline"],
            "hs_pipeline_stage": ticket_stages["closed" if resolved else "open"],
            "hs_ticket_priority": priority if priority in ticket_options["priority"] else None,
            "hs_ticket_category": category if category in ticket_options["category"] else None,
            "rl_csat": t["csat"] if ("tickets", "rl_csat") in optional else None,
        })))

    return {"companies": companies, "contacts": contacts, "deals": deals, "tickets": tickets,
            "contact_rows": contact_rows, "deal_rows": deal_rows, "ticket_rows": ticket_rows}


def resolve_pipelines(hs: HubSpot | None) -> tuple[dict, dict, dict]:
    if hs is None:  # dry run: HubSpot's defaults on a new portal
        stage_map = dict(zip(OPEN_STAGES, ["appointmentscheduled", "qualifiedtobuy", "presentationscheduled",
                                           "decisionmakerboughtin", "contractsent"]))
        stage_map.update({"Closed Won": "closedwon", "Closed Lost": "closedlost", "pipeline": "default"})
        return (stage_map, {"pipeline": "0", "open": "1", "closed": "4"},
                {"priority": {"LOW", "MEDIUM", "HIGH", "URGENT"},
                 "category": {"PRODUCT_ISSUE", "BILLING_ISSUE", "FEATURE_REQUEST", "GENERAL_INQUIRY"}})

    deal_pipe = hs.pipeline("deals")
    stages = sorted(deal_pipe["stages"], key=lambda s: s["displayOrder"])
    closed = [s for s in stages if s["metadata"].get("isClosed") == "true"]
    open_ = [s for s in stages if s["metadata"].get("isClosed") != "true"]
    won = next(s for s in closed if float(s["metadata"].get("probability", 0)) == 1.0)
    lost = next(s for s in closed if float(s["metadata"].get("probability", 1)) == 0.0)
    stage_map = {name: open_[min(i, len(open_) - 1)]["id"] for i, name in enumerate(OPEN_STAGES)}
    stage_map.update({"Closed Won": won["id"], "Closed Lost": lost["id"], "pipeline": deal_pipe["id"]})
    print("  Deal stage mapping: " + ", ".join(f"{k} -> {v}" for k, v in stage_map.items() if k != "pipeline"))

    t_pipe = hs.pipeline("tickets")
    t_stages = sorted(t_pipe["stages"], key=lambda s: s["displayOrder"])
    t_open = next(s for s in t_stages if s["metadata"].get("ticketState") == "OPEN")
    t_closed = next(s for s in t_stages if s["metadata"].get("ticketState") == "CLOSED")
    ticket_stages = {"pipeline": t_pipe["id"], "open": t_open["id"], "closed": t_closed["id"]}
    options = {"priority": hs.property_options("tickets", "hs_ticket_priority"),
               "category": hs.property_options("tickets", "hs_ticket_category")}
    return stage_map, ticket_stages, options


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    hs = None if args.dry_run else HubSpot(require_env("HUBSPOT_TOKEN"))
    optional = {(o, n) for o, n, *_ in OPTIONAL_PROPS}
    if hs:
        print("1. Custom properties")
        for obj, (name, label) in REQUIRED_PROPS.items():
            hs.ensure_property(obj, name, label, unique=True)
        optional = {(obj, name) for obj, name, label, t, ft in OPTIONAL_PROPS
                    if hs.ensure_property(obj, name, label, type_=t, field_type=ft)}
        print(f"  supabase_id on 4 objects + {len(optional)}/{len(OPTIONAL_PROPS)} optional properties")
        print("2. Pipelines")
    stage_map, ticket_stages, ticket_options = resolve_pipelines(hs)
    p = build_payloads(stage_map, ticket_stages, optional, ticket_options)

    if args.dry_run:
        print("Dry run: payloads built, nothing sent.")
        for obj in ("companies", "contacts", "deals", "tickets"):
            print(f"  {obj:<10}{len(p[obj]):>5} records  e.g. {json.dumps(p[obj][0][1])[:160]}...")
        print(f"  deal stages: {dict(Counter(stage_map[r['stage']] for r in p['deal_rows'].values()))}")
        return

    print("3. Upserting records")
    ids = {obj: hs.batch_upsert(obj, p[obj]) for obj in ("companies", "contacts", "deals", "tickets")}

    print("4. Associations")
    co, ct, dl, tk = ids["companies"], ids["contacts"], ids["deals"], ids["tickets"]
    links = {
        ("contacts", "companies"): [(ct[c], co[r["account_id"]]) for c, r in p["contact_rows"].items()
                                    if c in ct and r["account_id"] in co],
        ("deals", "companies"): [(dl[d], co[r["account_id"]]) for d, r in p["deal_rows"].items()
                                 if d in dl and r["account_id"] in co],
        ("deals", "contacts"): [(dl[d], ct[r["primary_contact_id"]]) for d, r in p["deal_rows"].items()
                                if d in dl and r["primary_contact_id"] in ct],
        ("tickets", "companies"): [(tk[t], co[r["account_id"]]) for t, r in p["ticket_rows"].items()
                                   if t in tk and r["account_id"] in co],
        ("tickets", "contacts"): [(tk[t], ct[r["contact_id"]]) for t, r in p["ticket_rows"].items()
                                  if t in tk and r["contact_id"] in ct],
    }
    for (a, b), pairs in links.items():
        print(f"  {a} -> {b}: {hs.associate(a, b, pairs)}/{len(pairs)}")

    print(f"\nHubSpot load done in {hs.calls} API calls: "
          + ", ".join(f"{len(v)} {k}" for k, v in ids.items()))


if __name__ == "__main__":
    main()
