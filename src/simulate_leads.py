"""Post realistic test leads to the n8n web-form webhook, covering every routing rule.

Each lead carries the route it should get; the list is saved to
.n8n-data/last_simulation.json so validate_routing.py can check n8n's decisions.
Built from the committed CSVs with a fixed seed, so every run sends the same leads.

Usage:
    python src/simulate_leads.py                  # 30 leads to http://localhost:5678/webhook/new-lead
    python src/simulate_leads.py --dry-run        # print them, send nothing
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import time

import requests
from faker import Faker

from config import DATA_DIR, ROOT

WEBHOOK = "http://localhost:5678/webhook/new-lead"
MANIFEST = ROOT / ".n8n-data" / "last_simulation.json"
rng = random.Random(2026)
fake = Faker("en_US")
fake.seed_instance(2026)


def read(table):
    with (DATA_DIR / f"{table}.csv").open() as f:
        return list(csv.DictReader(f))


def new_company(i: int, employees: int | None) -> dict:
    stem = ["Brightline", "Ridgeway", "Kettle Creek", "Sawtooth", "Bayside", "Ironbridge", "Tallgrass",
            "Northwind", "Clearpoint", "Juniper", "Harbor Point", "Blue Mesa"][i % 12]
    kind = ["Mechanical", "Facility Services", "Biomedical Services", "Fiber Networks", "Security Group",
            "Elevator Co", "Utility Contractors"][i % 7]
    name = f"{stem} {kind}"
    return {"company": name, "domain": f"{name.lower().replace(' ', '')}{i}.example.com", "employees": employees}


def person(domain: str, **extra) -> dict:
    first, last = fake.first_name(), fake.last_name()
    return {"first_name": first, "last_name": last, "email": f"{first.lower()}.{last.lower()}@{domain}", **extra}


def build_leads() -> list[dict]:
    accounts = read("accounts")
    contacts = read("contacts")
    leads = []

    def add(expected, note, lead):
        leads.append({"expected_route": expected, "case": note, "lead": lead})

    customers = [a for a in accounts if a["status"] == "active" and a["owner_id"]]
    for a in rng.sample(customers, 3):
        add("existing_customer", f"new person at customer {a['name']}",
            person(a["domain"], title=rng.choice(["Dispatch Manager", "IT Director", "VP of Service"]),
                   source="Inbound Web"))
    ownerless = [a for a in accounts if a["status"] == "active" and not a["owner_id"]]
    if ownerless:
        a = ownerless[0]
        add("existing_customer", f"customer {a['name']} has no owner: round-robin in its segment",
            person(a["domain"], title="Operations Manager", source="Event"))
    prospects = [a for a in accounts if a["status"] == "prospect"]
    for a in rng.sample(prospects, 2):
        add("existing_prospect", f"new person at open prospect {a['name']}",
            person(a["domain"], title="Director of Field Operations", source="Paid"))

    # Duplicates of owned contacts whose email appears only once (so the original is unambiguous)
    counts = {}
    for c in contacts:
        if c["email"]:
            key = c["email"].strip().lower()
            counts[key] = counts.get(key, 0) + 1
    owned = [c for c in contacts if c["owner_id"] and c["email"] and counts[c["email"].strip().lower()] == 1
             and "+" not in c["email"]]
    for c, variant in zip(rng.sample(owned, 3), ["upper", "alias", "spaces"]):
        local, dom = c["email"].strip().split("@")
        email = {"upper": c["email"].upper(), "alias": f"{local}+pricing@{dom}", "spaces": f"  {c['email']}  "}[variant]
        add("duplicate", f"returning contact {c['id']} ({variant} email)",
            {"first_name": c["first_name"], "last_name": c["last_name"], "email": email,
             "title": c["title"], "company": c["company_name"], "source": "Inbound Web"})

    for i in range(3):
        co = new_company(i, None)
        add("needs_enrichment", "company size not given",
            person(co["domain"], company=co["company"], title=rng.choice(["Service Manager", "Owner"]),
                   source=rng.choice(["Inbound Web", "Partner"])))
    for i in range(3, 6):
        co = new_company(i, rng.randint(3, 9))
        lead = person(co["domain"], company=co["company"], employees=str(co["employees"]), source="Outbound")
        add("nurture", "no title, tiny company, outbound: Cold score", lead)
    add("rejected", "no email and no last name", {"first_name": "Chris", "company": "Unknown", "source": "Paid"})
    add("rejected", "malformed email and no name", {"email": "not-an-email", "source": "Event"})

    messy = [
        ("ANDREA", "o'connell", "Dir. Field Ops", "texas", "Partner", 850),
        ("kevin", "NAKAMURA", "vp field ops", "New York", "Event", 4200),
        ("Lena", "Brandt", "OPERATIONS MANAGER", "fl.", "inbound", 75),
    ]
    for i, (first, last, title, state, source, emp) in enumerate(messy, start=6):
        co = new_company(i, emp)
        add("round_robin", "messy formatting gets cleaned",
            {"first_name": first, "last_name": last, "email": f"{first.lower()}.{last.lower().replace(chr(39), '')}@{co['domain']}".upper(),
             "title": title, "company": co["company"], "employees": f"{emp:,}", "state": state, "source": source})
    sizes = [45, 120, 180, 260, 640, 1500, 2600, 9000, 15000, 60]
    for i, emp in enumerate(sizes, start=9):
        co = new_company(i, emp)
        add("round_robin", f"{emp} employees",
            person(co["domain"], company=co["company"], employees=str(emp),
                   title=rng.choice(["Service Manager", "Director of Field Operations", "VP of Field Operations",
                                     "Chief Operating Officer", "Dispatch Manager"]),
                   state=rng.choice(["CA", "TX", "OH", "GA", "WA"]),
                   source=rng.choice(["Inbound Web", "Partner", "Event", "Paid"])))
    return leads


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between leads")
    args = ap.parse_args()
    leads = build_leads()
    if args.dry_run:
        for item in leads:
            print(f"{item['expected_route']:<18} {item['case']:<55} {json.dumps(item['lead'])[:90]}")
        return
    MANIFEST.parent.mkdir(exist_ok=True)
    MANIFEST.write_text(json.dumps(leads, indent=2))
    for i, item in enumerate(leads, 1):
        r = requests.post(WEBHOOK, json=item["lead"], timeout=15)
        r.raise_for_status()
        print(f"  {i:>2}/{len(leads)} sent  expect {item['expected_route']:<18} {item['case']}")
        time.sleep(args.delay)
    print(f"Sent {len(leads)} leads. Expectations saved to {MANIFEST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
