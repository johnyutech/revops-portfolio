"""The seeded plan for Week 5's ~100 conversations: which records they belong to and what each must contain.

The spec decides every planted fact (objections, competitors, churn theme, risk signals, next steps);
Claude only turns each spec into prose. So the answer key comes from this file, never from the prose.
Deterministic: same CSVs + same seed -> same spec.
"""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta

from config import AS_OF, DATA_DIR, ROOT, SEED
from conversations.taxonomy import (CONTROL_FEATURE, CREWMETRIC, CRM_REASON_TO_DRIVER, INTEGRATION,
                                    MISSING_FEATURE, OFFLINE_SYNC, PRICE, TRUVANE)

SPEC_SEED = SEED + 5
HEALTH_CSV = ROOT / "tableau" / "account_health.csv"   # latest Week 4 score per active account

# How often each planted objection comes up, by segment (the "varies by segment" pattern).
OBJECTION_RATES = {
    "SMB":        {PRICE: 0.60, INTEGRATION: 0.20, MISSING_FEATURE: 0.20},
    "Mid-Market": {PRICE: 0.25, INTEGRATION: 0.55, MISSING_FEATURE: 0.30},
    "Enterprise": {PRICE: 0.15, INTEGRATION: 0.35, MISSING_FEATURE: 0.60},
}
CONTROL_RATE = 0.30   # time-off calendar request, same rate whatever the outcome

# Lost deals sampled per CRM loss_reason ("" = no reason logged), and how many of each are planted
# as mislabeled: the call shows a different driver than the CRM picklist.
LOST_QUOTA = {"Price": 6, "Lost to Competitor": 9, "Missing Feature": 5, "No Decision / Status Quo": 5,
              "Timing / Budget": 2, "Champion Left": 1, "": 4}
MISLABELED = {"Price": (2, INTEGRATION), "No Decision / Status Quo": (2, "competitor")}
BLANK_DRIVERS = [INTEGRATION, PRICE, "competitor", MISSING_FEATURE]
N_WON, N_OPEN = 13, 15

STAGE_CALL = {"Prospecting": "discovery", "Discovery": "discovery", "Demo": "demo",
              "Proposal": "negotiation", "Negotiation": "negotiation"}


def _read(name: str) -> list[dict]:
    with (DATA_DIR / f"{name}.csv").open() as f:
        return list(csv.DictReader(f))


def _d(s: str) -> date | None:
    return date.fromisoformat(s[:10]) if s else None


def _between(rng: random.Random, a: date, b: date) -> date:
    return a + timedelta(days=rng.randint(0, max(0, (b - a).days)))


class _Data:
    def __init__(self):
        self.accounts = {a["id"]: a for a in _read("accounts")}
        self.opps = _read("opportunities")
        self.team = {t["id"]: t for t in _read("team_members")}
        self.contacts = {c["id"]: c for c in _read("contacts")}
        self.contacts_by_acc: dict[str, list[dict]] = {}
        for c in self.contacts.values():
            if c["account_id"] and c["first_name"] and c["last_name"]:
                self.contacts_by_acc.setdefault(c["account_id"], []).append(c)
        self.tickets_by_acc: dict[str, list[dict]] = {}
        for t in _read("support_tickets"):
            self.tickets_by_acc.setdefault(t["account_id"], []).append(t)
        with HEALTH_CSV.open() as f:
            self.health = {r["account_id"]: r for r in csv.DictReader(f)}

    def person(self, c: dict | None) -> dict | None:
        if not c:
            return None
        return {"contact_id": c["id"], "name": f"{c['first_name'].strip().title()} {c['last_name'].strip().title()}",
                "title": (c["title"] or "Operations Manager").strip()}

    def customer_people(self, acc_id: str, primary_id: str | None, rng: random.Random, n: int = 2) -> list[dict]:
        pool = sorted(self.contacts_by_acc.get(acc_id, []), key=lambda c: c["id"])
        first = [self.contacts[primary_id]] if primary_id and primary_id in self.contacts else []
        rest = [c for c in pool if not first or c["id"] != first[0]["id"]]
        rng.shuffle(rest)
        return [p for p in (self.person(c) for c in (first + rest)[:n]) if p]


def _objections(rng: random.Random, segment: str, scale: float = 1.0) -> list[str]:
    return [cat for cat, p in OBJECTION_RATES[segment].items() if rng.random() < p * scale]


def _sales_spec(d: _Data, o: dict, rng: random.Random, outcome: str) -> dict:
    acc = d.accounts[o["account_id"]]
    seg = o["segment"]
    created, close = _d(o["created_date"]), _d(o["close_date"])
    if outcome == "open":
        call_type = STAGE_CALL.get(o["stage"], "discovery")
        when = _between(rng, max(created, AS_OF - timedelta(days=40)), AS_OF - timedelta(days=1))
    else:
        call_type = "negotiation" if rng.random() < 0.6 else "demo"
        lo = created + timedelta(days=int((close - created).days * 0.5))
        when = _between(rng, lo, close - timedelta(days=1)) if close > created else close
    rep = d.team[o["owner_id"]]["full_name"]
    s = {
        "kind": "sales_call", "call_type": call_type, "opportunity_id": o["id"], "account_id": acc["id"],
        "company": acc["name"], "industry": acc["industry"] or "field services", "segment": seg, "tier": o["tier"],
        "deal_name": o["name"], "amount": float(o["amount"]) if o["amount"] else None, "source": o["source"],
        "stage": o["stage"], "outcome": outcome, "occurred_at": when.isoformat(), "rep": rep,
        "customer_people": d.customer_people(acc["id"], o["primary_contact_id"], rng),
        "crm_loss_reason": o["loss_reason"] if outcome == "lost" else None,
        "warm_partner_intro": o["source"] == "Partner",
        "objections": [], "competitors": [], "loss_driver": None, "mislabeled": False,
        "decision_maker_identified": rng.random() < (0.75 if outcome != "lost" else 0.5),
        "budget_stated": rng.random() < 0.6, "timeline_stated": rng.random() < 0.7,
        "feedback": [],   # the control request is assigned per outcome group in build_sales
        "include_contact_details": rng.random() < 0.25,   # a phone/email in the transcript, to test redaction
    }
    if outcome == "won":
        s["objections"] = [{"category": c, "resolved": True} for c in _objections(rng, seg)]
        s["sentiment"] = "positive"
    elif outcome == "open":
        s["objections"] = [{"category": c, "resolved": False} for c in _objections(rng, seg)]
        s["sentiment"] = "neutral" if s["objections"] else "positive"
    return s


def _plant_loss(s: dict, rng: random.Random, driver: str, mislabeled: bool) -> None:
    s["loss_driver"], s["mislabeled"], s["sentiment"] = driver, mislabeled, "negative"
    objs: list[str] = []
    if driver in (PRICE, INTEGRATION, MISSING_FEATURE):
        objs.append(driver)
    elif driver == "competitor":
        comp = TRUVANE if s["segment"] == "SMB" or rng.random() < 0.2 else CREWMETRIC
        s["competitors"].append({"name": comp, "context": "evaluating", "won_deal": True})
        objs.append(PRICE if comp == TRUVANE else MISSING_FEATURE)
    elif driver == "timing_budget":
        objs.append("timing_budget")
    elif driver == "no_decision":
        objs.append("change_management")
    # a secondary objection at half the segment rate, so drivers are not the only thing said
    objs += [c for c in _objections(rng, s["segment"], 0.5) if c not in objs]
    s["objections"] = [{"category": c, "resolved": False} for c in objs]


def build_sales(d: _Data, rng: random.Random) -> list[dict]:
    closed_lost = [o for o in d.opps if o["stage"] == "Closed Lost"]
    specs: list[dict] = []

    def pick(pool, n):  # partner deals first in a shuffled order, so warmth shows up in every bucket
        pool = sorted(pool, key=lambda o: o["id"])
        rng.shuffle(pool)
        partner = [o for o in pool if o["source"] == "Partner"][: max(1, n // 4)]
        rest = [o for o in pool if o not in partner]
        return (partner + rest)[:n]

    for reason, n in LOST_QUOTA.items():
        chosen = pick([o for o in closed_lost if o["loss_reason"] == reason], n)
        n_mis, true_driver = MISLABELED.get(reason, (0, None))
        for k, o in enumerate(chosen):
            s = _sales_spec(d, o, rng, "lost")
            if reason == "":
                _plant_loss(s, rng, BLANK_DRIVERS[k % len(BLANK_DRIVERS)], False)
            elif k < n_mis:
                _plant_loss(s, rng, true_driver, True)
            else:
                _plant_loss(s, rng, CRM_REASON_TO_DRIVER[reason], False)
            specs.append(s)

    won = [_sales_spec(d, o, rng, "won") for o in pick([o for o in d.opps if o["stage"] == "Closed Won"], N_WON)]
    for s in won[:3]:   # competitors also show up in deals Routelark won, just less often
        s["competitors"].append({"name": CREWMETRIC if s["segment"] != "SMB" else TRUVANE,
                                 "context": "evaluating", "won_deal": False})
    won[3]["competitors"].append({"name": TRUVANE, "context": "former", "won_deal": False})   # hard case
    specs += won

    open_pool = [o for o in d.opps if o["is_closed"] != "true" and o["amount"]]
    opened = [_sales_spec(d, o, rng, "open") for o in pick(open_pool, N_OPEN)]
    for s in opened[:3]:
        s["competitors"].append({"name": CREWMETRIC if s["segment"] != "SMB" else TRUVANE,
                                 "context": "evaluating", "won_deal": None})
    opened[3]["competitors"].append({"name": CREWMETRIC, "context": "incumbent", "won_deal": None})  # hard case
    specs += opened
    for outcome in ("lost", "won", "open"):   # exactly the same share in every outcome: no real association
        group = [s for s in specs if s["outcome"] == outcome]
        for s in rng.sample(group, round(CONTROL_RATE * len(group))):
            s["feedback"].append(CONTROL_FEATURE)
    for s in specs:
        s["next_steps"] = _next_steps(s, rng)
    return specs


def _next_steps(s: dict, rng: random.Random) -> list[dict]:
    if s["kind"] == "sales_call" and s["outcome"] == "lost":
        return []
    base = date.fromisoformat(s["occurred_at"])
    cust = s["customer_people"][0]["name"] if s["customer_people"] else "the customer"
    owner_rl = s.get("rep") or s.get("csm") or "Routelark"
    menu = {
        "sales_call": [("Send a revised proposal", owner_rl), ("Schedule a technical deep-dive with IT", owner_rl),
                       ("Share the QuickBooks/NetSuite integration guide", owner_rl),
                       ("Confirm the technician seat count", cust), ("Loop in the decision maker", cust)],
        "csm": [("Send the offline-sync fix timeline", owner_rl), ("Book an executive check-in", owner_rl),
                ("Run a dispatcher retraining session", owner_rl), ("Share usage report with the ops lead", owner_rl),
                ("Confirm renewal decision date", cust)],
    }["sales_call" if s["kind"] == "sales_call" else "csm"]
    steps = []
    for action, owner in rng.sample(menu, rng.randint(1, 3)):
        due = (base + timedelta(days=rng.choice([3, 5, 7, 10, 14]))).isoformat() if rng.random() < 0.6 else None
        steps.append({"action": action, "owner": owner, "due_date": due})
    return steps


# ------------------------------------------------------------------ support / CSM
SUPPORT_PLAN = [  # (scenario, count, churn_risk truth)
    ("pre_churn", 14, "high"), ("sliding", 6, "high"), ("hidden_risk", 5, None),
    ("expansion", 3, "low"), ("angry_not_at_risk", 3, "low"), ("healthy", 9, "low"),
]
HIDDEN_SIGNALS = [("evaluating_competitor", "high"), ("champion_leaving", "high"), ("budget_freeze", "medium"),
                  ("champion_leaving", "high"), ("budget_freeze", "medium")]
SLIDING = ["acc_0038", "acc_0130", "acc_0132", "acc_0138", "acc_0145", "acc_0184",
           "acc_0354", "acc_0357", "acc_0363", "acc_0391"]


def _support_base(d: _Data, acc: dict, rng: random.Random, scenario: str, when: date,
                  ticket_pool: list[dict]) -> dict:
    csm = d.team.get(acc["csm_id"], {}).get("full_name") or "Jasmine Patel"
    ticket = rng.choice(ticket_pool) if ticket_pool and rng.random() < 0.55 else None
    return {
        "kind": "support_ticket" if ticket else "csm_call", "call_type": "ticket_thread" if ticket else "check_in",
        "account_id": acc["id"], "company": acc["name"], "industry": acc["industry"] or "field services",
        "segment": acc["segment"], "tier": acc["tier"], "arr": float(acc["arr"]), "seats": int(acc["seats_purchased"] or 0),
        "renewal_date": acc["renewal_date"], "csm": csm,
        "ticket_id": ticket["id"] if ticket else None, "ticket_subject": ticket["subject"] if ticket else None,
        "occurred_at": (_d(ticket["created_at"]) if ticket else when).isoformat(),
        "customer_people": d.customer_people(acc["id"], None, rng),
        "scenario": scenario, "risk_signals": [], "feedback": [], "competitors": [], "objections": [],
        "expansion_signal": scenario == "expansion", "include_contact_details": rng.random() < 0.25,
    }


def build_support(d: _Data, rng: random.Random) -> list[dict]:
    specs: list[dict] = []
    churned = sorted([a for a in d.accounts.values() if a["status"] == "churned"], key=lambda a: a["id"])
    rng.shuffle(churned)
    for k, acc in enumerate(churned[:14]):
        churn = _d(acc["churn_date"])
        lo, hi = churn - timedelta(days=90), churn - timedelta(days=60)
        pool = [t for t in d.tickets_by_acc.get(acc["id"], []) if lo <= _d(t["created_at"]) <= hi]
        s = _support_base(d, acc, rng, "pre_churn", _between(rng, lo, hi), pool)
        s["churn_date"] = acc["churn_date"]
        s["feedback"] = [OFFLINE_SYNC] if k < 10 else ["integrations"]
        s["risk_signals"] = ["unresolved_product_issue", "low_adoption"] + (["executive_escalation"] if k % 3 == 0 else [])
        s["churn_risk"], s["sentiment"] = "high", "negative"
        specs.append(s)

    sliding = [d.accounts[a] for a in SLIDING]
    rng.shuffle(sliding)
    for k, acc in enumerate(sliding[:6]):
        lo, hi = AS_OF - timedelta(days=75), AS_OF - timedelta(days=5)
        pool = [t for t in d.tickets_by_acc.get(acc["id"], []) if lo <= _d(t["created_at"]) <= hi]
        s = _support_base(d, acc, rng, "sliding", _between(rng, lo, hi), pool)
        s["feedback"] = [OFFLINE_SYNC] if k < 4 else ["reporting"]
        s["risk_signals"] = ["unresolved_product_issue", "low_adoption"]
        s["churn_risk"], s["sentiment"] = "high", "negative"
        specs.append(s)

    green = sorted([d.accounts[a] for a, h in d.health.items() if h["band"] == "green"], key=lambda a: a["id"])
    soon = [a for a in green if AS_OF < _d(a["renewal_date"]) <= AS_OF + timedelta(days=180)]
    rng.shuffle(soon)
    used: set[str] = set()
    for (signal, risk), acc in zip(HIDDEN_SIGNALS, soon):
        s = _support_base(d, acc, rng, "hidden_risk", _between(rng, AS_OF - timedelta(days=45), AS_OF - timedelta(days=3)), [])
        s["kind"], s["call_type"], s["ticket_id"], s["ticket_subject"] = "csm_call", "check_in", None, None
        s["risk_signals"], s["churn_risk"], s["sentiment"] = [signal], risk, "neutral"
        if signal == "evaluating_competitor":
            s["competitors"].append({"name": CREWMETRIC, "context": "evaluating", "won_deal": None})
        s["health_band"] = "green"
        specs.append(s)
        used.add(acc["id"])

    rest = [a for a in green if a["id"] not in used]
    rng.shuffle(rest)
    outage = {"App down for all technicians", "Dispatch board not loading for anyone", "Mobile app login errors across team"}
    angry_pool = [a for a in rest if any(t["subject"] in outage for t in d.tickets_by_acc.get(a["id"], []))]
    for acc in angry_pool[:3]:
        pool = [t for t in d.tickets_by_acc[acc["id"]] if t["subject"] in outage]
        s = _support_base(d, acc, rng, "angry_not_at_risk", AS_OF, pool)
        s["kind"], s["call_type"] = "support_ticket", "ticket_thread"
        t = sorted(pool, key=lambda t: t["created_at"])[-1]
        s["ticket_id"], s["ticket_subject"], s["occurred_at"] = t["id"], t["subject"], _d(t["created_at"]).isoformat()
        s["churn_risk"], s["sentiment"] = "low", "negative"
        specs.append(s)
        used.add(acc["id"])

    rest = [a for a in rest if a["id"] not in used]
    for k, acc in enumerate(rest[:12]):
        scenario = "expansion" if k < 3 else "healthy"
        lo = AS_OF - timedelta(days=90)
        pool = [t for t in d.tickets_by_acc.get(acc["id"], []) if _d(t["created_at"]) >= lo]
        s = _support_base(d, acc, rng, scenario, _between(rng, lo, AS_OF - timedelta(days=2)), pool)
        s["churn_risk"] = "medium" if k == 11 else "low"
        if k == 11:
            s["risk_signals"] = ["unresolved_product_issue"]
        s["sentiment"] = "positive" if scenario == "expansion" else "neutral"
        if k in (5, 9):
            s["feedback"] = [OFFLINE_SYNC]   # base rate: healthy accounts mention it too, just rarely
        elif rng.random() < 0.4:
            s["feedback"] = [rng.choice(["reporting", "route_optimization", "sms_eta_notifications"])]
        specs.append(s)
    for s in specs:
        s["next_steps"] = _next_steps(s, rng)
    return specs


# ------------------------------------------------------------------ labels sample
def pick_label_sample(specs: list[dict]) -> list[str]:
    """20 conversations for blind human labels: 10 sales, 10 support, weighted to the hard cases."""
    rng = random.Random(SPEC_SEED + 1)
    sales = [s for s in specs if s["kind"] == "sales_call"]
    sup = [s for s in specs if s["kind"] != "sales_call"]

    def take(pool, n):
        pool = [s for s in pool if s["id"] not in chosen]
        return [s["id"] for s in rng.sample(pool, min(n, len(pool)))]
    chosen: list[str] = []
    for pool, n in [
        ([s for s in sales if s["mislabeled"]], 2), ([s for s in sales if s["crm_loss_reason"] == ""], 1),
        ([s for s in sales if s["outcome"] == "lost"], 2),
        ([s for s in sales if any(c["context"] != "evaluating" for c in s["competitors"])], 2),
        ([s for s in sales if s["outcome"] == "won"], 1), ([s for s in sales if s["outcome"] == "open"], 2),
        ([s for s in sup if s["scenario"] == "pre_churn"], 3), ([s for s in sup if s["scenario"] == "hidden_risk"], 2),
        ([s for s in sup if s["scenario"] == "angry_not_at_risk"], 2), ([s for s in sup if s["scenario"] == "expansion"], 1),
        ([s for s in sup if s["scenario"] == "sliding"], 1), ([s for s in sup if s["scenario"] == "healthy"], 1),
    ]:
        chosen += take(pool, n)
    return sorted(chosen)


def build_spec() -> list[dict]:
    d = _Data()
    rng = random.Random(SPEC_SEED)
    specs = build_sales(d, rng) + build_support(d, rng)
    specs.sort(key=lambda s: (s["kind"] != "sales_call", s["occurred_at"], s.get("opportunity_id") or s["account_id"]))
    n_sales = 0
    for k, s in enumerate(specs):
        if s["kind"] == "sales_call":
            n_sales += 1
            s["id"] = f"conv_s{n_sales:03d}"
        else:
            s["id"] = f"conv_c{k - n_sales + 1:03d}"
        s["target_words"] = random.Random(SPEC_SEED + k).randint(650, 1150)
    return specs
