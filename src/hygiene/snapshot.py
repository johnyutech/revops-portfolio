"""A point-in-time view of the CRM: HubSpot records plus the Supabase facts HubSpot doesn't hold
(deal reps, account owners, industry, account status)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone

CONTACT_PROPS = ["supabase_id", "email", "firstname", "lastname", "jobtitle", "state", "website", "company",
                 "rl_lead_source"]
COMPANY_PROPS = ["supabase_id", "name", "domain", "state", "lifecyclestage"]
DEAL_PROPS = ["supabase_id", "dealname", "amount", "dealstage", "closedate", "closed_lost_reason",
              "rl_last_activity_date"]


@dataclass(frozen=True)
class Contact:
    hs_id: str
    sid: str
    email: str | None
    first: str | None
    last: str | None
    title: str | None
    state: str | None
    website: str | None
    company: str | None
    lead_source: str | None
    company_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Company:
    hs_id: str
    sid: str
    name: str | None
    domain: str | None
    state: str | None
    lifecycle: str | None


@dataclass(frozen=True)
class Deal:
    hs_id: str
    sid: str
    name: str | None
    amount: float | None
    stage: str | None
    is_open: bool
    is_lost: bool
    close_date: date | None
    loss_reason: str | None
    last_activity: date | None


@dataclass
class Snapshot:
    contacts: list[Contact]
    companies: list[Company]
    deals: list[Deal]
    deal_rep: dict[str, str] = field(default_factory=dict)              # deal sid -> rep name
    account_owner: dict[str, str | None] = field(default_factory=dict)  # account sid -> owner id
    account_industry: dict[str, str | None] = field(default_factory=dict)
    account_status: dict[str, str] = field(default_factory=dict)        # active | churned | prospect


def _s(props: dict, key: str) -> str | None:
    v = props.get(key)
    if v is None:
        return None
    v = str(v)
    return v if v.strip() else None


def _date(v: str | None) -> date | None:
    if not v:
        return None
    if v.isdigit():  # epoch milliseconds
        return datetime.fromtimestamp(int(v) / 1000, tz=timezone.utc).date()
    return date.fromisoformat(v[:10])


def _float(v: str | None) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def parse_contact(raw: dict) -> Contact:
    p = raw.get("properties", {})
    assoc = raw.get("associations", {}).get("companies", {}).get("results", [])
    return Contact(hs_id=str(raw["id"]), sid=_s(p, "supabase_id") or "", email=_s(p, "email"),
                   first=_s(p, "firstname"), last=_s(p, "lastname"), title=_s(p, "jobtitle"),
                   state=_s(p, "state"), website=_s(p, "website"), company=_s(p, "company"),
                   lead_source=_s(p, "rl_lead_source"),
                   company_ids=frozenset(str(a["id"]) for a in assoc))


def parse_company(raw: dict) -> Company:
    p = raw.get("properties", {})
    return Company(hs_id=str(raw["id"]), sid=_s(p, "supabase_id") or "", name=_s(p, "name"),
                   domain=(_s(p, "domain") or "").lower() or None, state=_s(p, "state"),
                   lifecycle=_s(p, "lifecyclestage"))


def parse_deal(raw: dict, closed_won: set[str], closed_lost: set[str]) -> Deal:
    p = raw.get("properties", {})
    stage = _s(p, "dealstage")
    return Deal(hs_id=str(raw["id"]), sid=_s(p, "supabase_id") or "", name=_s(p, "dealname"),
                amount=_float(p.get("amount")), stage=stage,
                is_open=stage not in closed_won and stage not in closed_lost, is_lost=stage in closed_lost,
                close_date=_date(_s(p, "closedate")), loss_reason=_s(p, "closed_lost_reason"),
                last_activity=_date(_s(p, "rl_last_activity_date")))


def closed_stages(hs) -> tuple[set[str], set[str]]:
    """Won and lost stage ids of the default deal pipeline (same rule as load_hubspot.py)."""
    stages = hs.pipeline("deals")["stages"]
    closed = [s for s in stages if s["metadata"].get("isClosed") == "true"]
    won = {s["id"] for s in closed if float(s["metadata"].get("probability", 0)) == 1.0}
    lost = {s["id"] for s in closed if float(s["metadata"].get("probability", 1)) == 0.0}
    return won, lost


def load_snapshot(hs, conn) -> Snapshot:
    won, lost = closed_stages(hs)
    contacts = [parse_contact(r) for r in hs.list_all("contacts", CONTACT_PROPS, ("companies",))]
    companies = [parse_company(r) for r in hs.list_all("companies", COMPANY_PROPS)]
    deals = [parse_deal(r, won, lost) for r in hs.list_all("deals", DEAL_PROPS)]
    snap = Snapshot([c for c in contacts if c.sid], [c for c in companies if c.sid], [d for d in deals if d.sid])
    for sid, rep in conn.execute(
            "select o.id, t.full_name from opportunities o join team_members t on t.id = o.owner_id"):
        snap.deal_rep[sid] = rep
    for sid, owner, industry, status in conn.execute("select id, owner_id, industry, status from accounts"):
        snap.account_owner[sid] = owner
        snap.account_industry[sid] = industry
        snap.account_status[sid] = status
    return snap
