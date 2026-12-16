"""Generate Routelark's synthetic GTM dataset.

Writes one CSV per table to data/, the HubSpot subset to data/hubspot_subset.csv,
and ANSWER_KEY.md listing every planted pattern and every piece of planted mess.

Deterministic: the same SEED always produces byte-identical output.
"""
from __future__ import annotations

import csv
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
from faker import Faker

from config import AS_OF, COMPANY_DOMAIN, DATA_DIR, EMAIL_TLD, SEED, WINDOW_START
from answer_key import write_answer_key

rng = np.random.default_rng(SEED)
fake = Faker("en_US")
fake.seed_instance(SEED)

# --------------------------------------------------------------------------- #
# Reference data
# --------------------------------------------------------------------------- #
SEGMENTS = ["SMB", "Mid-Market", "Enterprise"]
SOURCES = ["Inbound Web", "Outbound", "Partner", "Event", "Paid"]
TIERS = {  # monthly price per seat, seat range
    "Starter": (40, 10, 35),
    "Growth": (55, 40, 120),
    "Scale": (70, 150, 600),
}
TIER_MIX = {
    "SMB": {"Starter": 0.78, "Growth": 0.22, "Scale": 0.0},
    "Mid-Market": {"Starter": 0.12, "Growth": 0.70, "Scale": 0.18},
    "Enterprise": {"Starter": 0.0, "Growth": 0.22, "Scale": 0.78},
}
OPEN_STAGES = ["Prospecting", "Discovery", "Demo", "Proposal", "Negotiation"]
LOSS_REASONS = {
    "No Decision / Status Quo": 0.28, "Lost to Competitor": 0.24, "Price": 0.18,
    "Timing / Budget": 0.14, "Missing Feature": 0.10, "Champion Left": 0.06,
}

INDUSTRIES = {  # industry: (weight, company-name suffixes)
    "HVAC & Plumbing": (0.24, ["Heating & Air", "Mechanical", "Plumbing & HVAC", "Comfort Systems", "Climate Services"]),
    "Facilities Management": (0.18, ["Facility Services", "Building Services", "Property Maintenance", "Facilities Group"]),
    "Medical Equipment Service": (0.14, ["Biomedical", "Medical Systems Service", "Imaging Service", "Clinical Engineering"]),
    "Telecom Field Services": (0.12, ["Communications", "Network Services", "Telecom Contractors", "Fiber Services"]),
    "Security Systems": (0.12, ["Security", "Alarm & Monitoring", "Integrated Security", "Fire & Safety"]),
    "Elevator & Escalator": (0.08, ["Elevator", "Lift Services", "Vertical Transport"]),
    "Utilities Contracting": (0.12, ["Utility Services", "Line Contractors", "Energy Services", "Power Services"]),
}
NAME_PREFIXES = ["Summit", "Bluewater", "Ironwood", "Northgate", "Redline", "Keystone", "Harborview",
                 "Cedar", "Granite", "Prairie", "Silverline", "Lakeshore", "Pinecrest", "Evergreen",
                 "Copperfield", "Westbrook", "Brightpath", "Oakridge", "Riverbend", "Stonebridge",
                 "Tri-County", "Metro", "Coastal", "Frontier", "Patriot", "Pioneer", "Allied", "United"]

STATES = [  # code, name, region, weight
    ("CA", "California", "West", 12), ("TX", "Texas", "Central", 10), ("FL", "Florida", "Southeast", 8),
    ("NY", "New York", "Northeast", 7), ("IL", "Illinois", "Central", 5), ("PA", "Pennsylvania", "Northeast", 5),
    ("OH", "Ohio", "Central", 4), ("GA", "Georgia", "Southeast", 4), ("NC", "North Carolina", "Southeast", 4),
    ("MI", "Michigan", "Central", 3), ("NJ", "New Jersey", "Northeast", 3), ("VA", "Virginia", "Southeast", 3),
    ("WA", "Washington", "West", 3), ("AZ", "Arizona", "West", 3), ("MA", "Massachusetts", "Northeast", 3),
    ("TN", "Tennessee", "Southeast", 2), ("CO", "Colorado", "West", 2), ("MN", "Minnesota", "Central", 2),
    ("MO", "Missouri", "Central", 2), ("OR", "Oregon", "West", 2), ("UT", "Utah", "West", 1),
    ("NV", "Nevada", "West", 1), ("SC", "South Carolina", "Southeast", 1), ("WI", "Wisconsin", "Central", 1),
]

TITLES = {  # persona title: weight by segment (SMB, MM, ENT)
    "Owner": (0.18, 0.0, 0.0),
    "General Manager": (0.12, 0.04, 0.0),
    "Operations Manager": (0.20, 0.12, 0.06),
    "Service Manager": (0.16, 0.16, 0.10),
    "Dispatch Manager": (0.14, 0.14, 0.10),
    "Office Manager": (0.12, 0.04, 0.0),
    "Director of Field Operations": (0.02, 0.16, 0.16),
    "VP of Field Operations": (0.0, 0.10, 0.14),
    "VP of Service": (0.0, 0.06, 0.10),
    "IT Director": (0.0, 0.08, 0.12),
    "Chief Operating Officer": (0.04, 0.06, 0.08),
    "Chief Financial Officer": (0.02, 0.04, 0.08),
    "Field Service Supervisor": (0.0, 0.0, 0.06),
}
TITLE_ABBREVIATIONS = {
    "VP of Field Operations": "VP Field Ops", "Director of Field Operations": "Dir. Field Ops",
    "Chief Operating Officer": "COO", "Chief Financial Officer": "CFO", "Operations Manager": "Ops Mgr",
    "Service Manager": "Svc Manager", "General Manager": "GM",
}
NICKNAMES = {
    "Robert": "Bob", "William": "Bill", "James": "Jim", "Michael": "Mike", "Richard": "Rick",
    "Joseph": "Joe", "Thomas": "Tom", "Christopher": "Chris", "Daniel": "Dan", "Matthew": "Matt",
    "Anthony": "Tony", "Steven": "Steve", "Andrew": "Andy", "Joshua": "Josh", "Kenneth": "Ken",
    "Elizabeth": "Liz", "Jennifer": "Jen", "Katherine": "Kate", "Margaret": "Maggie", "Patricia": "Pat",
    "Rebecca": "Becky", "Samantha": "Sam", "Jessica": "Jess", "Victoria": "Vicky", "Alexander": "Alex",
    "Benjamin": "Ben", "Nicholas": "Nick", "Jonathan": "Jon", "Timothy": "Tim", "Gregory": "Greg",
}

TICKET_SUBJECTS = {
    "Bug": ["Jobs not syncing to mobile app", "Dispatch board shows wrong technician status",
            "Duplicate work orders created", "Signature capture fails on Android", "Calendar view not loading"],
    "How-To": ["How do I set up recurring maintenance jobs?", "Adding a new technician seat",
               "Configuring job checklists", "Exporting completed jobs to CSV", "Setting technician skills"],
    "Billing": ["Invoice amount question", "Update billing contact", "Request W-9 and invoice copy",
                "Seat count on invoice looks wrong"],
    "Integration": ["QuickBooks sync failing", "NetSuite customer mapping error", "API rate limit questions",
                    "SSO login loop after IdP change"],
    "Feature Request": ["Request: bulk reschedule", "Request: custom fields on work orders",
                        "Request: technician time-off calendar", "Request: offline mode for photos"],
    "Outage": ["App down for all technicians", "Dispatch board not loading for anyone",
               "Mobile app login errors across team"],
}
TICKET_CATEGORY_MIX = {"How-To": 0.30, "Bug": 0.25, "Integration": 0.14, "Feature Request": 0.15,
                       "Billing": 0.11, "Outage": 0.05}

# Planted pattern levers ----------------------------------------------------- #
N_OPPS = 500
N_CUSTOMERS = 300
TARGET_TICKETS = 1500
TARGET_CONTACTS = 2000
DUP_RATE = 0.05
SEGMENT_MIX = {"SMB": 0.44, "Mid-Market": 0.34, "Enterprise": 0.22}
SOURCE_MIX = {"Inbound Web": 0.30, "Outbound": 0.25, "Partner": 0.15, "Event": 0.12, "Paid": 0.18}
BASE_WIN = {"SMB": 0.34, "Mid-Market": 0.30, "Enterprise": 0.30}
SOURCE_WIN_MULT = {"Partner": 1.75, "Inbound Web": 1.10, "Event": 1.0, "Paid": 0.85, "Outbound": 0.75}
CYCLE_MEDIAN_DAYS = {"SMB": 28, "Mid-Market": 62, "Enterprise": 125}
PARTNER_CYCLE_MULT = 0.62
STAR_REP, WEAK_REP = "tm_04", "tm_02"
REP_WIN_ADJ = {STAR_REP: +0.17, WEAK_REP: -0.18}
REP_SIZE_MULT = {STAR_REP: 1.18, WEAK_REP: 0.88}
REP_CYCLE_MULT = {STAR_REP: 0.90, WEAK_REP: 1.15}
QUARTER_WIN_MULT = {1: 0.88, 2: 1.0, 3: 1.0, 4: 1.28}
ANNUAL_CHURN = {"SMB": 0.17, "Mid-Market": 0.11, "Enterprise": 0.06}
TICKETS_PER_MONTH = {"SMB": 0.22, "Mid-Market": 0.45, "Enterprise": 0.90}
# Multipliers in the months before churn: index = months until churn (1 = final month)
PRECHURN_USAGE = {3: 0.82, 2: 0.62, 1: 0.44}
PRECHURN_TICKETS = {3: 2.5, 2: 3.5, 1: 5.0}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def pick(weights: dict):
    keys = list(weights)
    p = np.array([weights[k] for k in keys], dtype=float)
    return keys[rng.choice(len(keys), p=p / p.sum())]


def chance(p: float) -> bool:
    return bool(rng.random() < p)


def rand_date(start: date, end: date) -> date:
    return start + timedelta(days=int(rng.integers(0, (end - start).days + 1)))


def rand_ts(d: date, business_hours: bool = True) -> datetime:
    hour = int(rng.integers(8, 18)) if business_hours else int(rng.integers(0, 24))
    return datetime.combine(d, time(hour, int(rng.integers(0, 60)), int(rng.integers(0, 60))), tzinfo=timezone.utc)


def month_start(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # Feb 29
        return d.replace(year=d.year + n, day=28)


def months_between(a: date, b: date) -> int:
    """Whole calendar months from month(a) to month(b)."""
    return (b.year - a.year) * 12 + b.month - a.month


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def quarter(d: date) -> int:
    return (d.month - 1) // 3 + 1


# --------------------------------------------------------------------------- #
# Entities
# --------------------------------------------------------------------------- #
@dataclass
class Opp:
    id: str = ""
    segment: str = ""
    source: str = ""
    owner_id: str = ""
    tier: str = ""
    seats: int = 0
    amount: float | None = None
    created: date = None
    close: date = None
    stage: str = ""
    is_closed: bool = False
    is_won: bool = False
    loss_reason: str | None = None
    last_activity: date = None
    account_id: str = ""
    primary_contact_id: str | None = None
    stale: bool = False


@dataclass
class Account:
    id: str = ""
    name: str = ""
    domain: str = ""
    industry: str | None = None
    employees: int = 0
    region: str = ""
    state_code: str = ""
    state: str | None = None
    segment: str = ""
    status: str = "prospect"
    tier: str | None = None
    seats: int | None = None
    arr: float | None = None
    contract_start: date | None = None
    renewal_date: date | None = None
    churn_date: date | None = None
    owner_id: str | None = None
    csm_id: str | None = None
    created: date = None
    source: str | None = None
    seat_history: list = field(default_factory=list)   # [(effective_date, seats)]
    at_risk: bool = False


TEAM = [
    ("tm_01", "Maya Okafor", "AE", "SMB", date(2022, 3, 14)),
    ("tm_02", "Derek Holloway", "AE", "SMB", date(2023, 8, 7)),
    ("tm_03", "Luis Fernandez", "AE", "SMB", date(2021, 11, 1)),
    ("tm_04", "Priya Raman", "AE", "Mid-Market", date(2021, 5, 17)),
    ("tm_05", "Owen Gallagher", "AE", "Mid-Market", date(2022, 9, 12)),
    ("tm_06", "Hannah Brooks", "AE", "Mid-Market", date(2023, 2, 6)),
    ("tm_07", "Marcus Bell", "AE", "Enterprise", date(2020, 10, 5)),
    ("tm_08", "Sofia Lindqvist", "AE", "Enterprise", date(2022, 1, 10)),
    ("tm_09", "Jasmine Patel", "CSM", "SMB", date(2022, 6, 20)),
    ("tm_10", "Ethan Cho", "CSM", "Mid-Market", date(2021, 8, 2)),
    ("tm_11", "Rachel Moreno", "CSM", "Enterprise", date(2020, 4, 13)),
]
AES_BY_SEGMENT = defaultdict(list)
CSM_BY_SEGMENT = {}
for _id, _name, _role, _seg, _ in TEAM:
    if _role == "AE":
        AES_BY_SEGMENT[_seg].append(_id)
    else:
        CSM_BY_SEGMENT[_seg] = _id


def pricing(segment: str, owner_id: str | None) -> tuple[str, int, float]:
    tier = pick(TIER_MIX[segment])
    price, lo, hi = TIERS[tier]
    seats = int(round(rng.triangular(lo, lo + (hi - lo) * 0.3, hi)))
    seats = int(round(seats * REP_SIZE_MULT.get(owner_id, 1.0)))
    discount = rng.uniform(0.0, 0.18) * (0.5 if owner_id == STAR_REP else 1.0)
    amount = round(seats * price * 12 * (1 - discount), -2)
    return tier, seats, float(amount)


class NameFactory:
    def __init__(self):
        self.used_names, self.used_domains = set(), set()

    def company(self, industry: str) -> tuple[str, str]:
        suffixes = INDUSTRIES[industry][1]
        for _ in range(200):
            style = rng.random()
            stem = (NAME_PREFIXES[rng.integers(len(NAME_PREFIXES))] if style < 0.45
                    else fake.last_name() if style < 0.8 else f"{fake.last_name()} & {fake.last_name()}")
            name = f"{stem} {suffixes[rng.integers(len(suffixes))]}"
            if rng.random() < 0.3:
                name += [" Inc.", " LLC", " Co.", " Group"][rng.integers(4)]
            domain = f"{slug(name.replace(' Inc.', '').replace(' LLC', '').replace(' Co.', ''))}.{EMAIL_TLD}"
            if name not in self.used_names and domain not in self.used_domains:
                self.used_names.add(name)
                self.used_domains.add(domain)
                return name, domain
        raise RuntimeError("could not create a unique company name")


names = NameFactory()


def employees_for(segment: str) -> int:
    if segment == "SMB":
        return int(np.clip(rng.lognormal(math.log(70), 0.5), 15, 199))
    if segment == "Mid-Market":
        return int(np.clip(rng.lognormal(math.log(600), 0.55), 200, 1999))
    return int(np.clip(rng.lognormal(math.log(5000), 0.6), 2000, 40000))


def pick_state():
    weights = {i: s[3] for i, s in enumerate(STATES)}
    return STATES[pick(weights)]


def new_account(segment: str, created: date) -> Account:
    industry = pick({k: v[0] for k, v in INDUSTRIES.items()})
    name, domain = names.company(industry)
    code, _, region, _ = pick_state()
    return Account(name=name, domain=domain, industry=industry, employees=employees_for(segment),
                   region=region, state_code=code, segment=segment, created=created)


# --------------------------------------------------------------------------- #
# 1. Opportunities (drive which companies become customers)
# --------------------------------------------------------------------------- #
def generate_opportunities() -> list[Opp]:
    opps = []
    last_create = AS_OF - timedelta(days=3)
    for _ in range(N_OPPS):
        o = Opp()
        o.segment = pick(SEGMENT_MIX)
        o.source = pick(SOURCE_MIX)
        o.owner_id = AES_BY_SEGMENT[o.segment][rng.integers(len(AES_BY_SEGMENT[o.segment]))]
        o.created = rand_date(WINDOW_START, last_create)
        o.tier, o.seats, o.amount = pricing(o.segment, o.owner_id)

        cycle = CYCLE_MEDIAN_DAYS[o.segment] * rng.lognormal(0, 0.35)
        cycle *= PARTNER_CYCLE_MULT if o.source == "Partner" else 1.0
        cycle *= REP_CYCLE_MULT.get(o.owner_id, 1.0)
        natural_close = o.created + timedelta(days=max(7, int(cycle)))

        # End-of-year push: deals naturally landing in early January get pulled into late December.
        if natural_close.month == 1 and natural_close.day <= 25 and chance(0.6):
            pulled = date(natural_close.year - 1, 12, int(rng.integers(15, 32)))
            if pulled > o.created:
                natural_close = pulled

        p_win = BASE_WIN[o.segment] * SOURCE_WIN_MULT[o.source] * QUARTER_WIN_MULT[quarter(natural_close)]
        p_win = float(np.clip(p_win + REP_WIN_ADJ.get(o.owner_id, 0.0), 0.04, 0.88))
        will_win = chance(p_win)

        if not will_win:  # losses are usually called before the full cycle plays out
            natural_close = o.created + timedelta(days=max(5, int((natural_close - o.created).days * rng.uniform(0.55, 1.15))))

        if natural_close <= AS_OF:
            o.is_closed, o.is_won, o.close = True, will_win, natural_close
            o.stage = "Closed Won" if will_win else "Closed Lost"
            o.last_activity = o.close
            if not will_win:
                o.loss_reason = pick(LOSS_REASONS)
        else:
            o.close = natural_close
            progress = (AS_OF - o.created).days / max(1, (natural_close - o.created).days)
            o.stage = OPEN_STAGES[min(4, int(progress * 5))]
            o.last_activity = AS_OF - timedelta(days=int(rng.integers(0, 15)))
            o.last_activity = max(o.last_activity, o.created)
        opps.append(o)

    # Stalled deals: some deals that would have been lost instead sit open, untouched.
    for o in opps:
        age = (AS_OF - o.created).days
        if o.stage == "Closed Lost" and 90 <= age <= 330 and chance(0.30):
            o.is_closed, o.loss_reason, o.stale = False, None, True
            o.stage = OPEN_STAGES[int(rng.integers(1, 4))]
            o.last_activity = AS_OF - timedelta(days=int(rng.integers(35, min(age, 160) + 1)))
            o.last_activity = max(o.last_activity, o.created)
            if chance(0.5):  # half still show a close date in the past
                o.close = rand_date(o.last_activity, AS_OF - timedelta(days=5))
            else:
                o.close = AS_OF + timedelta(days=int(rng.integers(10, 60)))
        elif not o.is_closed and not o.stale and chance(0.12):
            o.stale = True
            o.last_activity = max(o.created, AS_OF - timedelta(days=int(rng.integers(31, 70))))
            if (AS_OF - o.last_activity).days < 31:
                o.stale = False
                o.last_activity = AS_OF - timedelta(days=int(rng.integers(0, 15)))
                o.last_activity = max(o.last_activity, o.created)

    opps.sort(key=lambda x: (x.created, x.segment, x.amount))
    for i, o in enumerate(opps, 1):
        o.id = f"opp_{i:04d}"
    return opps


# --------------------------------------------------------------------------- #
# 2. Accounts: customers won in the window, legacy customers, and prospects
# --------------------------------------------------------------------------- #
def generate_accounts(opps: list[Opp]) -> list[Account]:
    accounts: list[Account] = []
    won = [o for o in opps if o.is_won]
    for o in won:
        a = new_account(o.segment, o.created - timedelta(days=int(rng.integers(5, 90))))
        a.status, a.tier, a.seats, a.arr = "active", o.tier, o.seats, o.amount
        a.contract_start, a.owner_id, a.source = o.close, o.owner_id, o.source
        o.account_id = a
        accounts.append(a)

    n_legacy = N_CUSTOMERS - len(won)
    if n_legacy < 50:
        raise RuntimeError(f"too many wins ({len(won)}) to reach {N_CUSTOMERS} customers with legacy accounts")
    for _ in range(n_legacy):
        seg = pick(SEGMENT_MIX)
        owner = AES_BY_SEGMENT[seg][rng.integers(len(AES_BY_SEGMENT[seg]))]
        start = rand_date(date(2021, 6, 1), WINDOW_START - timedelta(days=1))
        a = new_account(seg, start - timedelta(days=int(rng.integers(30, 200))))
        a.status, a.contract_start, a.owner_id, a.source = "active", start, owner, pick(SOURCE_MIX)
        a.tier, a.seats, a.arr = pricing(seg, owner)
        accounts.append(a)

    # Some lost deals were earlier attempts at companies that bought later.
    won_by_seg = defaultdict(list)
    for o in won:
        won_by_seg[o.segment].append(o)
    unassigned = [o for o in opps if not o.is_won]
    for o in unassigned:
        if o.is_closed and chance(0.10):
            later = [w for w in won_by_seg[o.segment] if w.created > o.close + timedelta(days=60)]
            if later:
                o.account_id = later[rng.integers(len(later))].account_id

    # Remaining open/lost deals belong to prospect companies (some with repeat attempts).
    prospects_by_seg = defaultdict(list)
    for o in sorted((o for o in unassigned if not o.account_id), key=lambda x: x.created):
        pool = [p for p in prospects_by_seg[o.segment] if p.created < o.created - timedelta(days=120)]
        if pool and chance(0.28):
            o.account_id = pool[rng.integers(len(pool))]
            continue
        a = new_account(o.segment, o.created - timedelta(days=int(rng.integers(0, 45))))
        a.owner_id, a.source = o.owner_id, o.source
        o.account_id = a
        prospects_by_seg[o.segment].append(a)
        accounts.append(a)

    # Renewals and churn at each contract anniversary inside the window.
    for a in accounts:
        if a.status == "prospect":
            continue
        a.csm_id = CSM_BY_SEGMENT[a.segment]
        a.seat_history = [(a.contract_start, a.seats)]
        anniv = add_years(a.contract_start, 1)
        while anniv <= AS_OF:
            if anniv >= WINDOW_START + timedelta(days=95) and chance(ANNUAL_CHURN[a.segment]):
                a.status, a.churn_date = "churned", anniv
                break
            if chance(0.30):  # expansion at renewal
                a.seats = int(round(a.seats * rng.uniform(1.05, 1.25)))
                a.seat_history.append((anniv, a.seats))
            anniv = add_years(anniv, 1)
        a.renewal_date = a.churn_date or anniv
        a.arr = float(round(a.seats * TIERS[a.tier][0] * 12 * rng.uniform(0.85, 1.0), -2)) \
            if len(a.seat_history) > 1 else a.arr

    # At-risk: active accounts renewing soon whose usage is already sliding (for the health score).
    candidates = [a for a in accounts if a.status == "active"
                  and AS_OF < a.renewal_date <= AS_OF + timedelta(days=120)
                  and a.contract_start < AS_OF - timedelta(days=200)]
    for idx in rng.choice(len(candidates), size=min(10, len(candidates)), replace=False):
        candidates[int(idx)].at_risk = True

    accounts.sort(key=lambda a: (a.created, a.name))
    for i, a in enumerate(accounts, 1):
        a.id = f"acc_{i:04d}"
    for o in opps:
        o.account_id = o.account_id.id
    return accounts


# --------------------------------------------------------------------------- #
# 3. Contacts and leads
# --------------------------------------------------------------------------- #
def title_for(segment: str) -> str:
    col = SEGMENTS.index(segment)
    return pick({t: w[col] for t, w in TITLES.items() if w[col] > 0})


def make_email(first: str, last: str, domain: str) -> str:
    f, l = slug(first), slug(last)
    pattern = pick({"fl": 0.55, "f": 0.15, "fi_l": 0.20, "f_l": 0.10})
    local = {"fl": f"{f}.{l}", "f": f, "fi_l": f"{f[0]}{l}", "f_l": f"{f}_{l}"}[pattern]
    return f"{local}@{domain}"


def make_contact(cid_seq, *, company: str, domain: str, segment: str, employees: int | None,
                 state_code: str, account_id: str | None, owner_id: str | None, source: str | None,
                 stage: str, created: datetime) -> dict:
    first, last = fake.first_name(), fake.last_name()
    return {
        "id": None, "first_name": first, "last_name": last, "title": title_for(segment),
        "email": make_email(first, last, domain), "company_name": company, "company_domain": domain,
        "company_employees": employees, "state": state_code, "account_id": account_id,
        "owner_id": owner_id, "lead_source": source, "lifecycle_stage": stage, "created_at": created,
        "_segment": segment,
    }


def generate_contacts(accounts: list[Account], opps: list[Opp]) -> tuple[list[dict], dict]:
    contacts: list[dict] = []
    by_account = defaultdict(list)
    opps_by_account = defaultdict(list)
    for o in opps:
        opps_by_account[o.account_id].append(o)

    for a in accounts:
        a_opps = sorted(opps_by_account[a.id], key=lambda o: o.created)
        if a.status == "prospect":
            n = int(rng.integers(1, 4))
            has_open = any(not o.is_closed for o in a_opps)
            stage = "opportunity" if has_open else pick({"salesqualifiedlead": 0.5, "lead": 0.5})
            first_touch = a_opps[0].created if a_opps else a.created
        else:
            n = {"SMB": int(rng.integers(2, 4)), "Mid-Market": int(rng.integers(3, 6)),
                 "Enterprise": int(rng.integers(4, 8))}[a.segment]
            stage = "customer" if a.status == "active" else "other"
            first_touch = a_opps[0].created if a_opps else a.contract_start
        for k in range(n):
            created_d = first_touch - timedelta(days=int(rng.integers(0, 60))) if k == 0 \
                else rand_date(first_touch - timedelta(days=60), min(AS_OF, first_touch + timedelta(days=400)))
            c = make_contact(None, company=a.name, domain=a.domain, segment=a.segment, employees=a.employees,
                             state_code=a.state_code, account_id=a.id, owner_id=a.owner_id,
                             source=a.source if k == 0 else pick(SOURCE_MIX), stage=stage,
                             created=rand_ts(created_d))
            contacts.append(c)
            by_account[a.id].append(c)
        for o in a_opps:  # primary contact = earliest contact; lead source matches the deal source
            o.primary_contact_id = by_account[a.id][0]
        by_account[a.id][0]["lead_source"] = a_opps[0].source if a_opps else a.source

    # Leads at companies that are not accounts yet (the Week 2 routing queue).
    n_leads = int(TARGET_CONTACTS * (1 - DUP_RATE)) - len(contacts)
    lead_companies = []
    for _ in range(max(1, n_leads // 2)):
        seg = pick({"SMB": 0.55, "Mid-Market": 0.32, "Enterprise": 0.13})
        industry = pick({k: v[0] for k, v in INDUSTRIES.items()})
        name, domain = names.company(industry)
        lead_companies.append((name, domain, seg, employees_for(seg), pick_state()[0]))
    customers = [a for a in accounts if a.status == "active"]
    unlinked_ids = []
    for _ in range(n_leads):
        if chance(0.04):  # lead at an existing customer's domain that was never linked to the account
            a = customers[rng.integers(len(customers))]
            company = (a.name, a.domain, a.segment, a.employees, a.state_code)
            unlinked = True
        else:
            company = lead_companies[rng.integers(len(lead_companies))]
            unlinked = False
        name, domain, seg, emp, st = company
        owner = None if chance(0.55) else AES_BY_SEGMENT[seg][rng.integers(len(AES_BY_SEGMENT[seg]))]
        c = make_contact(None, company=name, domain=domain, segment=seg,
                         employees=emp if chance(0.8) else None, state_code=st, account_id=None,
                         owner_id=owner, source=pick(SOURCE_MIX),
                         stage=pick({"subscriber": 0.25, "lead": 0.40, "marketingqualifiedlead": 0.25,
                                     "salesqualifiedlead": 0.10}),
                         created=rand_ts(rand_date(WINDOW_START, AS_OF), business_hours=False))
        contacts.append(c)
        if unlinked:
            unlinked_ids.append(c)

    return contacts, {"unlinked": unlinked_ids, "by_account": by_account}


def plant_duplicates(contacts: list[dict]) -> list[tuple[dict, dict, str]]:
    n_dups = int(round(TARGET_CONTACTS * DUP_RATE))
    originals = [contacts[int(i)] for i in rng.choice(len(contacts), size=n_dups, replace=False)]
    kinds = {"email_case": 0.22, "plus_alias": 0.18, "nickname": 0.25, "personal_email": 0.15, "name_format": 0.20}
    pairs = []
    for orig in originals:
        d = dict(orig)
        kind = pick(kinds)
        first, last = orig["first_name"], orig["last_name"]
        local, domain = orig["email"].split("@")
        if kind == "email_case":
            d["email"] = f"{local.title()}@{domain.upper()}"
        elif kind == "plus_alias":
            d["email"] = f"{local}+{['trial', 'demo', 'webinar', 'news'][rng.integers(4)]}@{domain}"
        elif kind == "nickname":
            nick = NICKNAMES.get(first, first[:3] if len(first) > 4 else first + "y")
            d["first_name"] = nick
            d["email"] = f"{slug(nick)}.{slug(last)}@{domain}"
        elif kind == "personal_email":
            d["email"] = f"{slug(first)}{slug(last)}{rng.integers(1, 99)}@{['mailbox', 'inboxly', 'webpost'][rng.integers(3)]}.{EMAIL_TLD}"
            d["company_name"] = d["company_name"] if chance(0.5) else None
        else:  # name_format
            d["first_name"], d["last_name"] = first.lower(), f"{last.upper()} "
            d["email"] = orig["email"]
        if chance(0.5):  # the duplicate often is not linked to the account
            d["account_id"] = None
        d["lead_source"] = pick(SOURCE_MIX)
        d["lifecycle_stage"] = pick({"lead": 0.6, "subscriber": 0.2, "marketingqualifiedlead": 0.2})
        d["created_at"] = min(orig["created_at"] + timedelta(days=int(rng.integers(3, 300))),
                              datetime.combine(AS_OF, time(12), tzinfo=timezone.utc))
        contacts.append(d)
        pairs.append((orig, d, kind))
    return pairs


# --------------------------------------------------------------------------- #
# 4. Product usage and support tickets
# --------------------------------------------------------------------------- #
def active_months(a: Account) -> list[date]:
    first = max(month_start(a.contract_start), WINDOW_START)
    last = month_start(a.churn_date) if a.churn_date else month_start(AS_OF)
    months, m = [], first
    while m < last or (not a.churn_date and m == last):
        months.append(m)
        m = add_months(m, 1)
    return months


def seats_on(a: Account, d: date) -> int:
    seats = a.seat_history[0][1]
    for eff, s in a.seat_history:
        if eff <= d:
            seats = s
    return seats


def decline_index(a: Account, m: date) -> int | None:
    """Months until churn (1..3) for churners, or until the end of the window for at-risk accounts."""
    if a.churn_date:
        k = months_between(m, month_start(a.churn_date))
    elif a.at_risk:
        k = months_between(m, month_start(AS_OF)) + 1
    else:
        return None
    return k if 1 <= k <= 3 else None


def generate_usage(accounts: list[Account]) -> list[dict]:
    rows = []
    for a in accounts:
        if a.status == "prospect":
            continue
        base_util = rng.uniform(0.62, 0.92)
        adoption = {"dispatch_board": rng.uniform(0.80, 0.97), "mobile_app": rng.uniform(0.60, 0.90),
                    "route_optimization": 0.0 if a.tier == "Starter" else rng.uniform(0.30, 0.70)}
        for m in active_months(a):
            tenure = months_between(a.contract_start, m)
            ramp = {0: 0.45, 1: 0.72, 2: 0.90}.get(tenure, 1.0)
            k = decline_index(a, m)
            decline = PRECHURN_USAGE[k] if k else 1.0
            util = np.clip(base_util * ramp * decline * rng.normal(1.0, 0.04), 0.05, 1.0)
            seats = seats_on(a, m)
            active = max(1, int(round(seats * util)))
            logins = int(round(active * rng.normal(17, 2.5) * (decline ** 0.5)))
            row = {"account_id": a.id, "month": m, "seats_purchased": seats, "active_users": active,
                   "logins": max(logins, active)}
            for feat, base in adoption.items():
                val = 0.0 if base == 0 else np.clip(base * (decline ** 0.7) * rng.normal(1.0, 0.03), 0.0, 1.0)
                row[f"{feat}_adoption"] = round(float(val), 3)
            rows.append(row)
    return rows


def generate_tickets(accounts: list[Account], contacts_by_account: dict) -> list[dict]:
    plan = []
    for a in accounts:
        if a.status == "prospect":
            continue
        for m in active_months(a):
            k = decline_index(a, m)
            lam = TICKETS_PER_MONTH[a.segment] * (PRECHURN_TICKETS[k] if k else 1.0)
            plan.append((a, m, lam, k))
    scale = TARGET_TICKETS / sum(p[2] for p in plan)

    tickets = []
    for a, m, lam, k in plan:
        for _ in range(int(rng.poisson(lam * scale))):
            end = min(add_months(m, 1) - timedelta(days=1), AS_OF,
                      (a.churn_date - timedelta(days=1)) if a.churn_date else AS_OF)
            start = max(m, a.contract_start)
            if start > end:
                continue
            created = rand_ts(rand_date(start, end), business_hours=chance(0.85))
            troubled = k is not None
            priority = pick({"Low": 0.15, "Medium": 0.35, "High": 0.35, "Urgent": 0.15} if troubled
                            else {"Low": 0.30, "Medium": 0.42, "High": 0.21, "Urgent": 0.07})
            category = pick(TICKET_CATEGORY_MIX)
            median_h = {"Urgent": 5, "High": 20, "Medium": 44, "Low": 90}[priority]
            resolved = created + timedelta(hours=float(median_h * rng.lognormal(0, 0.6)))
            as_of_end = datetime.combine(AS_OF, time(23, 59), tzinfo=timezone.utc)
            resolved = None if resolved > as_of_end else resolved
            csat = None
            if resolved and chance(0.65):
                mean = 2.7 if troubled else 4.3
                csat = int(np.clip(round(rng.normal(mean, 0.8)), 1, 5))
            people = [c for c in contacts_by_account.get(a.id, [])]
            contact = people[rng.integers(len(people))] if people and chance(0.92) else None
            subjects = TICKET_SUBJECTS[category]
            tickets.append({"id": None, "account_id": a.id, "contact_id": contact,
                            "subject": subjects[rng.integers(len(subjects))], "created_at": created,
                            "resolved_at": resolved, "priority": priority, "category": category, "csat": csat})
    tickets.sort(key=lambda t: (t["created_at"], t["account_id"]))
    for i, t in enumerate(tickets, 1):
        t["id"] = f"tkt_{i:05d}"
    return tickets


# --------------------------------------------------------------------------- #
# 5. Data-quality mess for the Week 3 hygiene bot
# --------------------------------------------------------------------------- #
def plant_mess(accounts: list[Account], contacts: list[dict], opps: list[Opp]) -> dict:
    log = defaultdict(list)
    state_names = {s[0]: s[1] for s in STATES}

    def messy_state(code: str, kind_log: str, rec_id: str) -> str:
        r = rng.random()
        if r < 0.11:
            log[kind_log].append((rec_id, state_names[code]))
            return state_names[code]
        if r < 0.14:
            v = [code.lower(), state_names[code].lower(), f"{code}."][rng.integers(3)]
            log[kind_log].append((rec_id, v))
            return v
        return code

    for a in accounts:
        a.state = messy_state(a.state_code, "account_state_format", a.id)
        if chance(0.03):
            a.industry = None
            log["account_missing_industry"].append(a.id)
        if a.status != "prospect" and chance(0.02):
            a.owner_id = None
            log["account_missing_owner"].append(a.id)

    for c in contacts:
        c["state"] = messy_state(c["state"], "contact_state_format", c["id"])
        if c["title"] and chance(0.12):
            r = rng.random()
            orig = c["title"]
            if r < 0.5:
                c["title"] = orig.lower()
            elif r < 0.75:
                c["title"] = orig.upper()
            else:
                c["title"] = TITLE_ABBREVIATIONS.get(orig, orig.lower())
            if c["title"] != orig:
                log["contact_title_format"].append((c["id"], c["title"]))
        if chance(0.02):
            c["email"] = None
            log["contact_missing_email"].append(c["id"])
        if chance(0.03):
            c["lead_source"] = None
            log["contact_missing_lead_source"].append(c["id"])
        if chance(0.04):
            c["title"] = None
            log["contact_missing_title"].append(c["id"])

    for o in opps:
        if o.stage == "Closed Lost" and chance(0.12):
            o.loss_reason = None
            log["opp_lost_missing_reason"].append(o.id)
        if not o.is_closed and chance(0.06):
            o.amount = None
            log["opp_open_missing_amount"].append(o.id)
        if not o.is_closed and (AS_OF - o.last_activity).days >= 30:
            log["opp_stale_30d"].append(o.id)
        if not o.is_closed and o.close < AS_OF:
            log["opp_past_due_close_date"].append(o.id)
    return log


# --------------------------------------------------------------------------- #
# 6. HubSpot subset
# --------------------------------------------------------------------------- #
def hubspot_subset(accounts, contacts, opps, tickets, dup_pairs) -> list[tuple[str, str]]:
    chosen = []
    seen = set()

    def add(cid):
        if cid and cid not in seen:
            seen.add(cid)
            chosen.append(cid)

    by_id = {c["id"]: c for c in contacts}
    for o in opps:
        add(o.primary_contact_id)
    # Duplicates HubSpot can hold side by side (it dedupes on email, case-insensitive)
    emails = {(by_id[cid]["email"] or "").lower() for cid in chosen}
    for orig, dup, _ in dup_pairs:
        if len(chosen) >= 470:
            break
        o_email, d_email = (orig["email"] or "").lower(), (dup["email"] or "").lower()
        if o_email and d_email and o_email != d_email and d_email not in emails:
            add(orig["id"])
            add(dup["id"])
            emails.update({o_email, d_email})
    rest = [c for c in contacts if c["id"] not in seen and c["email"] and c["email"].lower() not in emails]
    for idx in rng.permutation(len(rest)):
        if len(chosen) >= 500:
            break
        c = rest[int(idx)]
        if c["email"].lower() in emails:
            continue
        add(c["id"])
        emails.add(c["email"].lower())
    chosen = chosen[:500]

    ticket_ids = sorted(tickets[int(i)]["id"] for i in rng.choice(len(tickets), size=300, replace=False))
    rows = [("company", a.id) for a in accounts]
    rows += [("contact", cid) for cid in sorted(chosen)]
    rows += [("deal", o.id) for o in opps]
    rows += [("ticket", t) for t in ticket_ids]
    return rows


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def write_csv(name: str, rows: list[dict], columns: list[str]) -> None:
    path = DATA_DIR / f"{name}.csv"
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for r in rows:
            out = []
            for col in columns:
                v = r.get(col)
                if isinstance(v, datetime):
                    v = v.strftime("%Y-%m-%d %H:%M:%S+00")
                elif isinstance(v, date):
                    v = v.isoformat()
                elif isinstance(v, bool):
                    v = "true" if v else "false"
                elif isinstance(v, float) and v.is_integer():
                    v = int(v)
                out.append("" if v is None else v)
            w.writerow(out)


def main() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    opps = generate_opportunities()
    accounts = generate_accounts(opps)
    contacts, ctx = generate_contacts(accounts, opps)
    dup_pairs = plant_duplicates(contacts)

    contacts.sort(key=lambda c: (c["created_at"], c["last_name"].strip().lower(), c["first_name"].lower()))
    for i, c in enumerate(contacts, 1):
        c["id"] = f"con_{i:05d}"
    for o in opps:
        o.primary_contact_id = o.primary_contact_id["id"]

    tickets = generate_tickets(accounts, ctx["by_account"])
    for t in tickets:
        t["contact_id"] = t["contact_id"]["id"] if t["contact_id"] else None
    usage = generate_usage(accounts)
    mess = plant_mess(accounts, contacts, opps)
    mess["contact_duplicates"] = [(o["id"], d["id"], kind) for o, d, kind in dup_pairs]
    mess["lead_unlinked_to_account"] = [(c["id"], c["company_domain"]) for c in ctx["unlinked"]]

    team_rows = [{"id": i, "full_name": n, "email": f"{slug(n.split()[0])}.{slug(n.split()[1])}@{COMPANY_DOMAIN}",
                  "role": r, "segment": s, "hire_date": h} for i, n, r, s, h in TEAM]
    account_rows = [{
        "id": a.id, "name": a.name, "domain": a.domain, "industry": a.industry, "employee_count": a.employees,
        "region": a.region, "state": a.state, "segment": a.segment, "status": a.status, "tier": a.tier,
        "seats_purchased": a.seats, "arr": a.arr, "contract_start": a.contract_start,
        "renewal_date": a.renewal_date, "churn_date": a.churn_date, "owner_id": a.owner_id,
        "csm_id": a.csm_id, "created_at": a.created} for a in accounts]
    opp_rows = [{
        "id": o.id, "account_id": o.account_id, "primary_contact_id": o.primary_contact_id,
        "owner_id": o.owner_id, "name": f"{next(a.name for a in accounts if a.id == o.account_id)} - {o.tier} ({o.seats} seats)",
        "stage": o.stage, "amount": o.amount, "tier": o.tier, "segment": o.segment, "source": o.source,
        "created_date": o.created, "close_date": o.close, "last_activity_date": o.last_activity,
        "is_closed": o.is_closed, "is_won": o.is_won, "loss_reason": o.loss_reason} for o in opps]

    write_csv("team_members", team_rows, ["id", "full_name", "email", "role", "segment", "hire_date"])
    write_csv("accounts", account_rows, list(account_rows[0]))
    write_csv("contacts", contacts, ["id", "first_name", "last_name", "title", "email", "company_name",
                                     "company_domain", "company_employees", "state", "account_id", "owner_id",
                                     "lead_source", "lifecycle_stage", "created_at"])
    write_csv("opportunities", opp_rows, list(opp_rows[0]))
    write_csv("product_usage_monthly", usage, list(usage[0]))
    write_csv("support_tickets", tickets, ["id", "account_id", "contact_id", "subject", "created_at",
                                           "resolved_at", "priority", "category", "csat"])
    subset = hubspot_subset(accounts, contacts, opps, tickets, dup_pairs)
    with (DATA_DIR / "hubspot_subset.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["object_type", "supabase_id"])
        w.writerows(subset)

    write_answer_key(accounts=accounts, opps=opps, mess=mess, team=TEAM, star=STAR_REP, weak=WEAK_REP)

    counts = Counter(t for t, _ in subset)
    print(f"Generated {len(team_rows)} team members, {len(accounts)} accounts "
          f"({sum(a.status != 'prospect' for a in accounts)} customers), {len(contacts)} contacts, "
          f"{len(opps)} opportunities, {len(usage)} usage rows, {len(tickets)} tickets -> {DATA_DIR}")
    print(f"HubSpot subset: {dict(counts)}")


if __name__ == "__main__":
    main()
