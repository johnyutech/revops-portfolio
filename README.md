# Routelark RevOps Stack

A working revenue operations stack for a fictional B2B SaaS company, built as a portfolio project for **GTM automation, sales analytics and customer success** roles.

- **Week 1: the data foundation.** Two years of realistic, reproducible GTM data is loaded into a Postgres warehouse (Supabase) and a live CRM (HubSpot), with the two systems linked record by record.
- **Week 2: [lead routing in n8n](#week-2-lead-routing-in-n8n).** Every new lead is cleaned, scored and assigned to the right rep in under a second, synced to HubSpot and announced in Slack. A Python checker re-derives each decision independently.

## The company
**Routelark** sells field-service scheduling and dispatch software to companies with technicians in the field (HVAC, facilities, medical equipment, telecom). It has three annual tiers (Starter, Growth, Scale), three sales segments (SMB, Mid-Market, Enterprise), 8 AEs and 3 CSMs. Full profile: [COMPANY.md](COMPANY.md).

## What's in the data
| Table | Rows | What it represents |
|---|---|---|
| `team_members` | 11 | 8 Account Executives (3 SMB, 3 Mid-Market, 2 Enterprise) + 3 CSMs |
| `accounts` | ~560 | 300 customers (active or churned) + ~260 prospect companies with open/lost deals |
| `contacts` | 2,000 | Customer contacts plus inbound/outbound leads, many at companies that aren't accounts yet |
| `opportunities` | 500 | New-business deals from Prospecting to Closed Won/Lost, Dec 2024 – Nov 2026 |
| `product_usage_monthly` | ~5,200 | Seats, active users, logins and feature adoption per customer per month |
| `support_tickets` | ~1,450 | Priority, category, resolution time and CSAT |

The data is a snapshot as of **2026-11-30**, generated with a fixed seed, so every run produces identical output.

**Analysis can find real signal in it:** partner deals win more and close faster, Enterprise deals are bigger and slower, one rep clearly outperforms and one clearly underperforms, bookings spike in Q4, and churned accounts show falling usage and rising tickets in the months before they leave.

**Real CRM mess is planted in it** for the hygiene bot to find: duplicate contacts (case, `+alias`, nickname and personal-email variants), missing required fields, stale open deals, past-due close dates, and states and titles written inconsistently.

Every pattern and every planted problem is listed with record IDs in [ANSWER_KEY.md](ANSWER_KEY.md) (spoilers). `validate.py` re-finds each one from the data itself.

## Data model
```mermaid
erDiagram
    TEAM_MEMBERS ||--o{ ACCOUNTS : "owns (AE) / manages (CSM)"
    TEAM_MEMBERS ||--o{ CONTACTS : "owns (null = unrouted lead)"
    TEAM_MEMBERS ||--o{ OPPORTUNITIES : owns
    ACCOUNTS ||--o{ CONTACTS : "has (null = no account yet)"
    ACCOUNTS ||--o{ OPPORTUNITIES : has
    ACCOUNTS ||--o{ PRODUCT_USAGE_MONTHLY : "uses (customers only)"
    ACCOUNTS ||--o{ SUPPORT_TICKETS : raises
    CONTACTS ||--o{ OPPORTUNITIES : "primary contact"
    CONTACTS ||--o{ SUPPORT_TICKETS : submits

    TEAM_MEMBERS { text id PK  text full_name  text role  text segment }
    ACCOUNTS { text id PK  text name  text domain  text industry  int employee_count  text segment  text status  text tier  numeric arr  date contract_start  date renewal_date  date churn_date  text owner_id FK  text csm_id FK }
    CONTACTS { text id PK  text email  text title  text company_domain  text account_id FK  text owner_id FK  text lead_source  text lifecycle_stage  timestamptz created_at }
    OPPORTUNITIES { text id PK  text account_id FK  text primary_contact_id FK  text owner_id FK  text stage  numeric amount  text source  date created_date  date close_date  date last_activity_date  text loss_reason }
    PRODUCT_USAGE_MONTHLY { text account_id PK  date month PK  int seats_purchased  int active_users  int logins  numeric route_optimization_adoption }
    SUPPORT_TICKETS { text id PK  text account_id FK  text contact_id FK  text priority  text category  timestamptz created_at  timestamptz resolved_at  smallint csat }
```
Schema: [supabase/migrations/0001_init.sql](supabase/migrations/0001_init.sql), with primary and foreign keys, check constraints, and indexes on every foreign key and dashboard filter column. Row-level security is enabled, so Supabase's public API keys can't read the data.

### Where each record lives
| | Supabase (warehouse) | HubSpot (CRM) |
|---|---|---|
| Accounts | all | all, as **companies** |
| Contacts | all 2,000 | 500: every deal's primary contact, ~50 duplicate pairs HubSpot can hold side by side, and a random sample. Tickets link to a contact only when that contact is in the 500 |
| Opportunities | all | all, as **deals** (stages mapped to HubSpot's default pipeline) |
| Support tickets | all | 300 |
| Product usage | all | (stays in the warehouse) |

Every HubSpot record carries a unique **`supabase_id`** property (for example `acc_0042`), so the systems join one-to-one and the CRM can always be reconciled against the warehouse.

## Design choices
- **Reproducible:** one seed and a fixed "as of" date mean the answer key never drifts.
- **Re-runnable loads:** Supabase is truncated and reloaded in a single transaction, so a failed run changes nothing. HubSpot uses batch **upsert** keyed on `supabase_id`, so running twice updates records instead of duplicating them.
- **Respects HubSpot limits:** batches of 100, about 8 requests per second (under the 100-per-10-seconds cap), and exponential backoff that honors `Retry-After` on 429 and 5xx responses. Free portals cap custom properties, so only `supabase_id` is required. Extra fields are created if allowed, and otherwise their values go in the record's description.
- **Safe synthetic data:** every company and email domain is a subdomain of the reserved `example.com` (for example `jane.doe@redlinemechanical.example.com`), so no record points at a real business or inbox. HubSpot rejects the bare `.example` TLD, which is why the subdomain form is used.
- **HubSpot sets its own create dates:** `createdate` is read-only on upsert, so each company, deal and ticket keeps its original date in its description. Supabase holds the exact timestamps. Credentials are read from `.env`, which git ignores, and are never printed.

## How to run
Prerequisites: Python 3.10+, a free [Supabase](https://supabase.com) project and a free [HubSpot](https://www.hubspot.com) account.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # then fill in the two values
python run_all.py       # generate -> Supabase -> HubSpot -> validate
```

| Variable | Where to find it |
|---|---|
| `SUPABASE_DB_URL` | Supabase → **Connect** → *Session pooler* connection string (works on IPv4 networks). Replace `[YOUR-PASSWORD]` **including the brackets** with your database password |
| `HUBSPOT_TOKEN` | HubSpot → **Development → Keys → Service keys** → *Create a service key* (older accounts: Settings → Integrations → Private apps). Add 16 scopes: `crm.objects.{companies,contacts,deals,tickets}.{read,write}` and `crm.schemas.{companies,contacts,deals,tickets}.{read,write}`, then copy the `pat-…` key |

Tip: in HubSpot, turn off *Settings → Objects → Companies → "Create and associate companies with contacts"*. Otherwise HubSpot auto-creates extra companies from lead email domains.

Individual steps:
```bash
python src/generate_data.py          # CSVs in data/ + ANSWER_KEY.md
python src/load_supabase.py          # --reset drops tables first after a schema change
python src/load_hubspot.py --dry-run # builds payloads without calling the API
python src/validate.py --source csv  # validate without any credentials
python run_all.py --skip-hubspot     # Supabase only
```

## Week 2: lead routing in n8n
An [n8n](https://n8n.io) workflow ([n8n/lead_routing.json](n8n/lead_routing.json)) routes leads from two entry points:
- **Web form:** a webhook receives a lead and routes it immediately.
- **Backlog sweep:** every 15 minutes (or on demand), any contact with no owner and no routing history is picked up and routed.

![The lead-routing workflow in the n8n editor](docs/n8n_workflow.png)

```mermaid
flowchart LR
    A[Web form webhook] --> N
    B[Every 15 min / sweep webhook] --> F[Fetch unrouted contacts] --> N
    N[Normalize & score] --> L[Look up account & duplicates] --> D{Decide route}
    D -->|new lead in segment| R[Next AE in rotation] --> S
    D -->|account owner / duplicate / nurture| S[Save contact + audit log<br/>Supabase]
    S --> H[Upsert contact<br/>HubSpot] --> K[Notify #lead-routing<br/>Slack]
    H -.->|error| E[Log HubSpot error]
```

**Routing rules, applied in priority order**

| # | Route | When | Who gets it |
|---|---|---|---|
| 1 | `rejected` | no valid email and no full name | nobody; logged only |
| 2 | `duplicate` | same normalized email (case, spaces, `+alias`) or same name at the same domain | the original's owner |
| 3 | `existing_customer` | email domain matches a customer account | the account's AE; its CSM is notified. If the account has no AE, the next AE in its segment |
| 4 | `existing_prospect` | email domain matches an open prospect account | that account's AE |
| 5 | `nurture` | score below 50 (Cold) | marketing nurture, no rep |
| 6 | `needs_enrichment` | company size unknown | SMB rotation, flagged for enrichment |
| 7 | `round_robin` | everything else | next AE in the segment (SMB < 200 employees, Mid-Market < 2,000, Enterprise) |

**Lead score (0–100)** = title seniority (up to 35) + lead source (up to 25; Partner highest, since partner deals win 1.7× as often in this data) + company size fit (up to 25) + profile completeness (up to 15). Hot is 75 or more, Warm 50–74, Cold below 50.

**Design choices**
- **Fair round-robin:** a counter per segment in the `routing_state` table is bumped atomically in SQL, so concurrent leads never get the same slot, and every assignment records the slot it used.
- **Full audit trail:** every decision writes a `lead_routing_log` row with the route, the reason in plain English, the score, the fields that intake cleaning changed (for example `vp field ops` → `VP of Field Operations`), the raw payload and the HubSpot and Slack status.
- **Re-runnable and safe:** routing upserts the contact by `supabase_id`, so re-sending a lead updates it instead of duplicating it. Backlog contacts keep their stored values; only the owner, score and lifecycle stage are written.
- **Failures stay visible:** HubSpot calls retry 3 times. If they still fail, the error is recorded on the log row and the lead stays routed in Supabase. A Slack outage never blocks routing.

**Results** (`python src/validate_routing.py`, 19/19 checks pass)

| Check | Result |
|---|---|
| Backlog | 173 unowned contacts routed in 84 seconds; 0 left |
| Web leads | 30 test leads covering every rule (customer and prospect domains, `+alias` duplicates, messy formatting, missing size, Cold, junk), each given the expected route |
| Scores | 203 of 203 match an independent Python re-implementation |
| Round-robin | SMB 30/30/30 · Mid-Market 18/17/17 · Enterprise 13/12; every slot used once |
| HubSpot | 193 of 193 routed contacts synced with rep, score, grade and reason |
| Slack | a message in `#lead-routing` for each of the 27 routed web leads, plus one summary per backlog sweep |
| Speed to lead | median 0.2 s from form post to assigned rep |

What `#lead-routing` shows: a summary after each backlog sweep, then one message per lead with the rep (and CSM, for customers), the reason and how the score was built.

![Lead notifications in the #lead-routing Slack channel](docs/slack_lead_routing.png)

### Run it
Prerequisites: Week 1 loaded, Node 24 (`brew install node@24`) and a Slack [incoming webhook](https://api.slack.com/messaging/webhooks) URL in `.env` as `SLACK_WEBHOOK_URL` (optional; routing works without it).

```bash
mkdir -p .n8n-runtime && (cd .n8n-runtime && echo '{"name":"routelark-n8n-runtime","private":true}' > package.json && PATH="/opt/homebrew/opt/node@24/bin:$PATH" npm install n8n@2)
python src/setup_n8n.py          # HubSpot properties, n8n credentials from .env, import + publish the workflow
n8n/start.sh                     # n8n on http://localhost:5678
curl -X POST http://localhost:5678/webhook/sweep-backlog   # route the backlog now
python src/simulate_leads.py     # 30 test web-form leads
python src/validate_routing.py   # check every decision
```

The workflow's code and SQL live as plain files in [n8n/code](n8n/code) and [n8n/sql](n8n/sql), and [src/build_workflow.py](src/build_workflow.py) assembles them into the workflow JSON, so every change is reviewable in git. Credentials are created inside n8n from `.env` and are never stored in the exported workflow.

## Repo layout
```
COMPANY.md       fictional company, pricing, ICP, segments
ANSWER_KEY.md    planted patterns and mess, with record IDs (generated)
data/            generated CSVs (committed for BI tools) + hubspot_subset.csv
supabase/        SQL migrations (0001 data model, 0002 lead routing)
src/             generate_data.py, load_supabase.py, load_hubspot.py, validate.py, hubspot.py (API client)
                 build_workflow.py, setup_n8n.py, simulate_leads.py, validate_routing.py (Week 2)
n8n/             lead_routing.json (workflow), code/ (JavaScript nodes), sql/ (queries), start.sh
run_all.py       one command for the whole pipeline
```

## Roadmap
| Week | Build | What it uses from this data |
|---|---|---|
| **1** | Data foundation ✅ | — |
| **2** | ✅ **n8n lead-routing workflow:** score and assign new leads to the right AE by segment and account match, then notify the rep | Unassigned leads (`owner_id` null), `company_employees`, `lead_source`, leads at existing customer domains |
| **3** | **CRM hygiene bot:** find and fix duplicates, missing fields, stale deals and format drift in HubSpot, and post a weekly digest | The planted mess, scored against `ANSWER_KEY.md` |
| **4** | **Pipeline dashboard (Tableau/Power BI) + customer health score:** win rates, cycle time, rep performance and seasonality, plus a usage + ticket + CSAT health score that flags at-risk renewals | Opportunities, usage and tickets. The answer key lists 10 at-risk accounts the score should catch |
