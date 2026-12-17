"""What is wrong in the CRM: safe fixes the bot makes itself, issues a person must review,
gaps it only reports, and duplicate contacts."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from hygiene.rules import (canonical_email, clean_domain, email_domain, first_names_match, is_personal_domain,
                           normalize_name, normalize_state, normalize_title)
from hygiene.snapshot import Contact, Snapshot

STALE_DAYS = 30
CUSTOMER_STATUSES = {"active", "churned"}


@dataclass(frozen=True)
class Fix:
    obj: str            # contacts | companies
    hs_id: str
    sid: str
    prop: str           # HubSpot property, or "association:company"
    before: str | None
    after: str          # new value, or the company's HubSpot id for links
    category: str       # state | title | name | account_link


@dataclass(frozen=True)
class Issue:
    record_sid: str
    issue_type: str     # loss_reason | no_amount | stale | past_due | no_owner
    obj: str            # deals | companies
    hs_id: str
    label: str
    rep: str | None
    detail: dict = field(default_factory=dict, compare=False, hash=False)


@dataclass(frozen=True)
class DupPair:
    survivor: Contact
    loser: Contact
    reason: str         # email | name_company

    @property
    def key(self) -> str:
        return f"{self.survivor.sid}|{self.loser.sid}"


# ------------------------------------------------------------------ auto-fixes
def plan_fixes(s: Snapshot) -> list[Fix]:
    fixes: list[Fix] = []
    for c in s.contacts:
        new_state = normalize_state(c.state)
        if new_state and new_state != c.state:
            fixes.append(Fix("contacts", c.hs_id, c.sid, "state", c.state, new_state, "state"))
        new_title = normalize_title(c.title)
        if new_title:
            fixes.append(Fix("contacts", c.hs_id, c.sid, "jobtitle", c.title, new_title, "title"))
        for prop, value in (("firstname", c.first), ("lastname", c.last)):
            new_name = normalize_name(value)
            if new_name:
                fixes.append(Fix("contacts", c.hs_id, c.sid, prop, value, new_name, "name"))
    for co in s.companies:
        new_state = normalize_state(co.state)
        if new_state and new_state != co.state:
            fixes.append(Fix("companies", co.hs_id, co.sid, "state", co.state, new_state, "state"))
    fixes.extend(_account_links(s))
    return fixes


def _account_links(s: Snapshot) -> list[Fix]:
    """Link a contact to the company with its domain, only when exactly one company has it
    and the contact's email isn't a personal mailbox."""
    by_domain: dict[str, list] = defaultdict(list)
    for co in s.companies:
        if co.domain:
            by_domain[clean_domain(co.domain)].append(co)
    out = []
    for c in s.contacts:
        dom = email_domain(c.email)
        if dom and is_personal_domain(dom):
            continue
        dom = clean_domain(c.website) or dom
        matches = by_domain.get(dom or "", [])
        if len(matches) == 1 and matches[0].hs_id not in c.company_ids:
            co = matches[0]
            out.append(Fix("contacts", c.hs_id, c.sid, "association:company", None, co.hs_id, "account_link"))
    return out


def unfixable(s: Snapshot) -> dict[str, list[str]]:
    """Values that look wrong but have no safe fix: found, left for a human."""
    bad_state = [r.sid for r in [*s.contacts, *s.companies]
                 if r.state and normalize_state(r.state) is None]
    return {"state": bad_state}


# --------------------------------------------------------------- review issues
def find_issues(s: Snapshot, as_of: date) -> list[Issue]:
    stale_before = as_of - timedelta(days=STALE_DAYS)
    out: list[Issue] = []
    for d in s.deals:
        rep = s.deal_rep.get(d.sid)
        detail = {"amount": d.amount, "close_date": str(d.close_date) if d.close_date else None,
                  "last_activity": str(d.last_activity) if d.last_activity else None}
        label = d.name or d.sid
        if d.is_lost and not d.loss_reason:
            out.append(Issue(d.sid, "loss_reason", "deals", d.hs_id, label, rep, detail))
        if not d.is_open:
            continue
        if d.amount is None:
            out.append(Issue(d.sid, "no_amount", "deals", d.hs_id, label, rep, detail))
        if d.last_activity and d.last_activity < stale_before:
            out.append(Issue(d.sid, "stale", "deals", d.hs_id, label, rep, detail))
        if d.close_date and d.close_date < as_of:
            out.append(Issue(d.sid, "past_due", "deals", d.hs_id, label, rep, detail))
    for co in s.companies:
        if s.account_status.get(co.sid) in CUSTOMER_STATUSES and not s.account_owner.get(co.sid):
            out.append(Issue(co.sid, "no_owner", "companies", co.hs_id, co.name or co.sid, None,
                             {"status": s.account_status[co.sid]}))
    return out


def find_gaps(s: Snapshot) -> dict[str, list[str]]:
    return {
        "contact_email": [c.sid for c in s.contacts if not c.email],
        "contact_lead_source": [c.sid for c in s.contacts if not c.lead_source],
        "contact_title": [c.sid for c in s.contacts if not c.title],
        "company_industry": [co.sid for co in s.companies if not s.account_industry.get(co.sid)],
    }


# ------------------------------------------------------------------ duplicates
def _company_key(c: Contact) -> str | None:
    dom = email_domain(c.email)
    return (clean_domain(c.website)
            or (dom if dom and not is_personal_domain(dom) else None)
            or (c.company.strip().lower() if c.company else None))


def _rank(c: Contact) -> tuple:
    dom = email_domain(c.email)
    corporate = bool(dom and not is_personal_domain(dom))
    return (not corporate, c.sid)  # corporate email first, then the oldest record


def find_duplicates(contacts: list[Contact]) -> list[DupPair]:
    """Pairs (survivor <- loser). Matches on canonical email, or on nickname-aware full name at the
    same company. Overlapping matches are grouped so every pair in a group shares one survivor."""
    parent = {c.sid: c.sid for c in contacts}
    reason: dict[frozenset, str] = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def link(a: Contact, b: Contact, why: str):
        reason.setdefault(frozenset((a.sid, b.sid)), why)
        parent[find(a.sid)] = find(b.sid)

    by_email: dict[str, list[Contact]] = defaultdict(list)
    by_name: dict[tuple, list[Contact]] = defaultdict(list)
    for c in contacts:
        if (e := canonical_email(c.email)):
            by_email[e].append(c)
        key = _company_key(c)
        if c.last and key:
            by_name[(c.last.strip().lower(), key)].append(c)
    for group in by_email.values():
        for other in group[1:]:
            link(group[0], other, "email")
    for group in by_name.values():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if first_names_match(a.first, b.first):
                    link(a, b, "name_company")

    clusters: dict[str, list[Contact]] = defaultdict(list)
    for c in contacts:
        clusters[find(c.sid)].append(c)
    pairs = []
    for members in clusters.values():
        if len(members) < 2:
            continue
        survivor = min(members, key=_rank)
        for m in sorted(members, key=lambda c: c.sid):
            if m is not survivor:
                why = reason.get(frozenset((survivor.sid, m.sid)), "name_company")
                pairs.append(DupPair(survivor, m, why))
    return pairs
