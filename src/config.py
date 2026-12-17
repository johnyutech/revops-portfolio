"""Shared settings: paths, the fixed seed and "today" for the dataset, and credentials."""
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MIGRATIONS_DIR = ROOT / "supabase" / "migrations"
ANSWER_KEY_PATH = ROOT / "ANSWER_KEY.md"

SEED = 20261130
# The dataset is a snapshot as of this date, so "stale" and "pre-churn" windows
# never drift no matter when the scripts are run.
AS_OF = date(2026, 11, 30)
WINDOW_START = date(2024, 12, 1)   # 24 months of history: Dec 2024 - Nov 2026

# Fictional domains are subdomains of the reserved example.com (RFC 2606), so no record points at a real
# company or mailbox. (HubSpot rejects emails on the bare .example TLD.)
EMAIL_TLD = "example.com"
COMPANY_DOMAIN = f"routelark.{EMAIL_TLD}"

# Tables in load order (parents before children) with their CSV files.
TABLES = [
    "team_members",
    "accounts",
    "contacts",
    "opportunities",
    "product_usage_monthly",
    "support_tickets",
]

load_dotenv(ROOT / ".env")


def require_env(name: str) -> str:
    """Return an env var or exit with a message that names the variable, never its value."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing {name}. Copy .env.example to .env and fill it in.")
    return value


def has_env(name: str) -> bool:
    return bool(os.environ.get(name, "").strip())
