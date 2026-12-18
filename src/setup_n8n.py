"""One-time (re-runnable) setup for the Week 2 lead-routing workflow.

1. Creates the HubSpot contact properties routing writes to.
2. Imports the Supabase and HubSpot credentials into n8n's own encrypted store,
   reading them from .env. They pass through a temp file that only you can read
   and that is deleted right after.
3. Builds n8n/lead_routing.json, imports it, and publishes (activates) it.

Run it while n8n is stopped; then start n8n with n8n/start.sh.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit

import build_workflow
from config import ROOT, require_env
from hubspot import HubSpot

N8N_BIN = ROOT / ".n8n-runtime" / "node_modules" / ".bin" / "n8n"
NODE_BIN_DIR = "/opt/homebrew/opt/node@24/bin"
ROUTING_PROPS = [
    ("rl_assigned_rep", "Assigned Rep (Routelark)", "string", "text"),
    ("rl_lead_score", "Lead Score (Routelark)", "number", "number"),
    ("rl_lead_grade", "Lead Grade (Routelark)", "string", "text"),
    ("rl_routing_reason", "Routing Reason (Routelark)", "string", "textarea"),
]


def n8n_env() -> dict:
    env = dict(os.environ)
    env.update({
        "PATH": f"{NODE_BIN_DIR}:{env.get('PATH', '')}",
        "N8N_USER_FOLDER": str(ROOT / ".n8n-data"),
        "N8N_DIAGNOSTICS_ENABLED": "false",
        "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS": "true",
        "GENERIC_TIMEZONE": "America/Los_Angeles",
    })
    return env


def n8n(*args: str) -> None:
    result = subprocess.run([str(N8N_BIN), *args], env=n8n_env(), capture_output=True, text=True)
    out = (result.stdout + result.stderr).strip().splitlines()
    print("  " + "\n  ".join(line for line in out[-4:] if line.strip()))
    if result.returncode != 0:
        raise SystemExit(f"n8n {args[0]} failed (exit {result.returncode})")


def credentials() -> list[dict]:
    url = urlsplit(require_env("SUPABASE_DB_URL"))
    return [
        {"id": build_workflow.PG_CRED["postgres"]["id"], "name": build_workflow.PG_CRED["postgres"]["name"],
         "type": "postgres",
         "data": {"host": url.hostname, "port": url.port or 5432, "database": url.path.lstrip("/") or "postgres",
                  "user": unquote(url.username or ""), "password": unquote(url.password or ""),
                  "ssl": "require", "allowUnauthorizedCerts": True}},
        {"id": build_workflow.HS_CRED["httpHeaderAuth"]["id"], "name": build_workflow.HS_CRED["httpHeaderAuth"]["name"],
         "type": "httpHeaderAuth",
         "data": {"name": "Authorization", "value": f"Bearer {require_env('HUBSPOT_TOKEN')}"}},
    ]


def main() -> None:
    if not N8N_BIN.exists():
        raise SystemExit("n8n is not installed. See docs/lead-routing.md > Run it.")

    print("1. HubSpot routing properties")
    hs = HubSpot(require_env("HUBSPOT_TOKEN"))
    for name, label, type_, field in ROUTING_PROPS:
        hs.ensure_property("contacts", name, label, type_=type_, field_type=field)
    print(f"  {', '.join(p[0] for p in ROUTING_PROPS)} ready")

    print("2. n8n credentials (stored encrypted in .n8n-data)")
    (ROOT / ".n8n-data").mkdir(mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".json", dir=ROOT / ".n8n-data")
    try:
        with os.fdopen(fd, "w") as f:  # mkstemp creates the file readable by you only
            json.dump(credentials(), f)
        n8n("import:credentials", f"--input={tmp}")
    finally:
        os.remove(tmp)

    print("3. Workflow")
    build_workflow.main()
    n8n("import:workflow", f"--input={build_workflow.WORKFLOW_PATH}")
    n8n("publish:workflow", f"--id={build_workflow.WORKFLOW_ID}")
    print("\nDone. Start n8n with:  n8n/start.sh   (then open http://localhost:5678)")


if __name__ == "__main__":
    main()
