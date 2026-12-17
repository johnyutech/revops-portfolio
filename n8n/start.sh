#!/usr/bin/env bash
# Start the local n8n instance for the Routelark lead-routing workflow.
# Only SLACK_WEBHOOK_URL is passed through from .env; the database and HubSpot
# credentials live in n8n's encrypted credential store (see src/setup_n8n.py).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SLACK_WEBHOOK_URL="$(grep -E '^SLACK_WEBHOOK_URL=' "$ROOT/.env" 2>/dev/null | head -1 | cut -d= -f2- || true)"
export SLACK_WEBHOOK_URL
export PATH="/opt/homebrew/opt/node@24/bin:$PATH"
export N8N_USER_FOLDER="$ROOT/.n8n-data"
export N8N_BLOCK_ENV_ACCESS_IN_NODE=false   # lets the Slack node read $env.SLACK_WEBHOOK_URL
export N8N_DIAGNOSTICS_ENABLED=false
export N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=true
export GENERIC_TIMEZONE="America/Los_Angeles"
exec "$ROOT/.n8n-runtime/node_modules/.bin/n8n" start
