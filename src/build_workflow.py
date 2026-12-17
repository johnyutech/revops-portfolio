"""Assemble n8n/lead_routing.json from the readable source files in n8n/code and n8n/sql.

The workflow's logic lives in plain .js and .sql files so it can be reviewed and
diffed like normal code; this script wires them into n8n nodes. The output holds
credential *references* only (ids and names), never secrets.
"""
from __future__ import annotations

import json
import uuid

from config import ROOT

N8N_DIR = ROOT / "n8n"
WORKFLOW_PATH = N8N_DIR / "lead_routing.json"
WORKFLOW_ID = "RoutelarkLeadRtg"
PG_CRED = {"postgres": {"id": "RoutelarkPgSupa1", "name": "Supabase Postgres (Routelark)"}}
HS_CRED = {"httpHeaderAuth": {"id": "RoutelarkHubSpot", "name": "HubSpot service key (Routelark)"}}
BUILD = "Build HubSpot & Slack payloads"


def _id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"routelark/{name}"))


def code(name: str) -> str:
    return (N8N_DIR / "code" / f"{name}.js").read_text()


def sql(name: str) -> str:
    return (N8N_DIR / "sql" / f"{name}.sql").read_text()


def node(name, type_, version, pos, params, **extra):
    return {"id": _id(name), "name": name, "type": f"n8n-nodes-base.{type_}", "typeVersion": version,
            "position": list(pos), "parameters": params, **extra}


def pg(name, pos, query, replacement=None, **extra):
    params = {"operation": "executeQuery", "query": query, "options": {}}
    if replacement:
        params["options"]["queryReplacement"] = replacement
    return node(name, "postgres", 2.6, pos, params, credentials=PG_CRED, **extra)


def js(name, pos, source, mode="runOnceForEachItem"):
    return node(name, "code", 2, pos, {"mode": mode, "jsCode": source})


def if_true(name, pos, expression):
    return node(name, "if", 2.2, pos, {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [{"id": _id(name + "/c"), "leftValue": expression, "rightValue": True,
                            "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
            "combinator": "and",
        },
        "options": {},
    })


def http_json(name, pos, url, body_expr, *, hubspot=False, **extra):
    params = {"method": "POST", "url": url, "sendBody": True, "specifyBody": "json", "jsonBody": body_expr,
              "options": {} if hubspot else {"response": {"response": {"responseFormat": "text"}}}}
    if hubspot:
        params.update({"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"})
        extra["credentials"] = HS_CRED
    return node(name, "httpRequest", 4.2, pos, params, **extra)


def sticky(name, pos, size, content, color=7):
    return {"id": _id(name), "name": name, "type": "n8n-nodes-base.stickyNote", "typeVersion": 1,
            "position": list(pos), "parameters": {"content": content, "width": size[0], "height": size[1], "color": color}}


LEAD = "={{ JSON.stringify($json.lead) }}"
BUILT_LEAD = "{{ JSON.stringify($('" + BUILD + "').item.json.lead) }}"


def build() -> dict:
    nodes = [
        sticky("Note: intake", (-80, -260), (700, 220),
               "## 1. Intake\nTwo ways in:\n- **Web form webhook** (`POST /webhook/new-lead`): real time, one lead\n"
               "- **Backlog sweep** every 15 minutes, or on demand (`POST /webhook/sweep-backlog`): every contact "
               "with no owner that routing hasn't processed yet\n\nEach lead is cleaned (email, names, title, state) "
               "and scored 0-100.", color=5),
        sticky("Note: route", (700, -260), (900, 220),
               "## 2. Route (one lead at a time)\nRules in priority order: **rejected** → **duplicate** keeps its owner → "
               "**existing customer** goes to the account AE (CSM copied) → **open prospect** goes to its AE → "
               "**Cold** score goes to nurture → **unknown size** goes to the SMB pool, flagged → otherwise "
               "**round-robin** in the segment.\nThe rotation counter lives in Supabase and is bumped atomically.", color=4),
        sticky("Note: write", (1680, -260), (1100, 220),
               "## 3. Write back & notify\nSupabase: contact owner, score, lifecycle + a `lead_routing_log` row (the audit trail).\n"
               "HubSpot: upsert the contact by `supabase_id` with rep, score, grade and the reason. "
               "Failures go to the error branch and are logged; the lead is never dropped.\n"
               "Slack: a message per web lead; one summary per backlog sweep.", color=6),

        node("Web form lead", "webhook", 2, (0, 0),
             {"httpMethod": "POST", "path": "new-lead", "responseMode": "onReceived", "options": {}},
             webhookId=_id("webhook/new-lead")),
        node("Every 15 minutes", "scheduleTrigger", 1.2, (0, 200),
             {"rule": {"interval": [{"field": "minutes", "minutesInterval": 15}]}}),
        node("Sweep backlog now", "webhook", 2, (0, 400),
             {"httpMethod": "POST", "path": "sweep-backlog", "responseMode": "onReceived", "options": {}},
             webhookId=_id("webhook/sweep-backlog")),
        pg("Fetch unrouted backlog", (240, 300), sql("fetch_backlog")),
        js("Normalize & score lead", (480, 100), code("normalize_and_score")),
        node("Loop over leads", "splitInBatches", 3, (720, 100), {"batchSize": 1, "options": {}}),
        pg("Look up account & duplicates", (960, 200), sql("lookup_context"), LEAD),
        js("Decide route", (1200, 200), code("decide_route")),
        if_true("Needs round-robin?", (1420, 200), "={{ $json.lead.needs_rotation }}"),
        pg("Next AE in rotation", (1640, 100), sql("next_rep"), LEAD),
        pg("Save contact & audit log", (1860, 200), sql("save_assignment"), LEAD),
        js(BUILD, (2080, 200), code("build_payloads")),
        if_true("Push to HubSpot?", (2300, 200), "={{ $json.hubspot_body !== null }}"),
        http_json("Upsert contact in HubSpot", (2520, 100),
                  "https://api.hubapi.com/crm/v3/objects/contacts/batch/upsert",
                  "={{ JSON.stringify($json.hubspot_body) }}", hubspot=True,
                  retryOnFail=True, maxTries=3, waitBetweenTries=2000, onError="continueErrorOutput"),
        pg("Mark HubSpot synced", (2760, 0), sql("mark_hubspot"),
           "=" + BUILT_LEAD + ", {{ String(!($json.errors && $json.errors.length)) }}, "
           "{{ $json.errors ? JSON.stringify($json.errors).slice(0, 500) : '-' }}"),
        pg("Log HubSpot error", (2760, 200), sql("mark_hubspot"),
           "=" + BUILT_LEAD + ", {{ 'false' }}, "
           "{{ String(($json.error && ($json.error.message || JSON.stringify($json.error))) || 'HubSpot request failed').slice(0, 500) }}"),
        if_true("Notify in Slack?", (3000, 200), "={{ $('" + BUILD + "').item.json.slack_body !== null }}"),
        http_json("Post to #lead-routing", (3220, 100), "={{ $env.SLACK_WEBHOOK_URL }}",
                  "={{ JSON.stringify($('" + BUILD + "').item.json.slack_body) }}", onError="continueRegularOutput"),
        pg("Mark Slack notified", (3440, 100), sql("mark_slack"), "=" + BUILT_LEAD + ", {{ String(!$json.error) }}"),
        js("Summarize sweep", (960, -60), code("summarize_sweep"), mode="runOnceForAllItems"),
        http_json("Post sweep summary", (1200, -60), "={{ $env.SLACK_WEBHOOK_URL }}",
                  "={{ JSON.stringify($json.slack_body) }}", onError="continueRegularOutput"),
    ]

    def to(target, index=0):
        return {"node": target, "type": "main", "index": index}

    connections = {
        "Web form lead": {"main": [[to("Normalize & score lead")]]},
        "Every 15 minutes": {"main": [[to("Fetch unrouted backlog")]]},
        "Sweep backlog now": {"main": [[to("Fetch unrouted backlog")]]},
        "Fetch unrouted backlog": {"main": [[to("Normalize & score lead")]]},
        "Normalize & score lead": {"main": [[to("Loop over leads")]]},
        # splitInBatches v3: output 0 = done, output 1 = next item
        "Loop over leads": {"main": [[to("Summarize sweep")], [to("Look up account & duplicates")]]},
        "Look up account & duplicates": {"main": [[to("Decide route")]]},
        "Decide route": {"main": [[to("Needs round-robin?")]]},
        "Needs round-robin?": {"main": [[to("Next AE in rotation")], [to("Save contact & audit log")]]},
        "Next AE in rotation": {"main": [[to("Save contact & audit log")]]},
        "Save contact & audit log": {"main": [[to(BUILD)]]},
        BUILD: {"main": [[to("Push to HubSpot?")]]},
        "Push to HubSpot?": {"main": [[to("Upsert contact in HubSpot")], [to("Notify in Slack?")]]},
        # httpRequest with continueErrorOutput: output 0 = success, output 1 = error
        "Upsert contact in HubSpot": {"main": [[to("Mark HubSpot synced")], [to("Log HubSpot error")]]},
        "Mark HubSpot synced": {"main": [[to("Notify in Slack?")]]},
        "Log HubSpot error": {"main": [[to("Notify in Slack?")]]},
        "Notify in Slack?": {"main": [[to("Post to #lead-routing")], [to("Loop over leads")]]},
        "Post to #lead-routing": {"main": [[to("Mark Slack notified")]]},
        "Mark Slack notified": {"main": [[to("Loop over leads")]]},
        "Summarize sweep": {"main": [[to("Post sweep summary")]]},
    }
    return {
        "id": WORKFLOW_ID,
        "name": "Routelark: Lead Routing",
        "active": False,
        "nodes": nodes,
        "connections": connections,
        "settings": {"executionOrder": "v1", "timezone": "America/Los_Angeles", "saveDataSuccessExecution": "all",
                     "saveManualExecutions": True},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": True},
        "tags": [],
    }


def main() -> None:
    WORKFLOW_PATH.write_text(json.dumps(build(), indent=2) + "\n")
    print(f"Wrote {WORKFLOW_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
