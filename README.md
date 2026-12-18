# Routelark RevOps Stack

A working revenue operations stack for a fictional B2B SaaS company, built as a portfolio project for **GTM automation, sales analytics and customer success** roles.

**[▶ Open the live dashboard](https://johnyutech.github.io/revops-portfolio/dashboard/)**: pipeline performance and renewals at risk, built from this repo's data.

- **Week 1: the data foundation.** Two years of realistic, reproducible GTM data is loaded into a Postgres warehouse (Supabase) and a live CRM (HubSpot), with the two systems linked record by record.
- **Week 2: [lead routing in n8n](#week-2-lead-routing-in-n8n).** Every new lead is cleaned, scored and assigned to the right rep in under a second, synced to HubSpot and announced in Slack. A Python checker re-derives each decision independently.
- **Week 3: [a CRM hygiene bot](#week-3-crm-hygiene-bot).** A weekly bot fixes safe formatting problems in HubSpot by itself and sends duplicates, money and ownership problems to a person as HubSpot tasks. Its Slack digest leads with the pipeline dollars that can't be trusted. It found 100% of the planted problems, with 0 merges nobody approved.
- **Week 4: [a pipeline dashboard and customer health score](#week-4-pipeline-dashboard-and-customer-health-score).** One page leads with the $684k of red ARR renewing in the next 120 days and a ranked call list for the CSMs, then retention (91.8% gross revenue retention over 12 months), how much open pipeline is trustworthy, and rep, source and loss analysis. Every headline number is recomputed independently in SQL.

- **Week 5: [conversation intelligence](#week-5-conversation-intelligence).** 100 sales and CSM conversations, tied to real deals and accounts, are read into a strict schema and written back to HubSpot as fields, tasks and drafted follow-ups. It finds that 5 green-health accounts ($994k ARR) have renewal risk only visible in what the customer said, and that the CRM loss reason is wrong or blank on 9 of 32 lost deals. Accuracy is measured against the plan and against blind human labels.

- **[Revenue Retention Analysis](#revenue-retention-analysis).** A [one-page memo](analysis/retention/MEMO.md) for a VP of Customer Success: three customers were 54% of the $1.78M ARR lost in 12 months, and 15 named renewals ($1.68M) need work now. Backed by SQL that reconciles every quarter.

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

## Week 3: CRM hygiene bot
**$3.6M of $9.7M open pipeline (38%) can't be trusted.** Those deals have had no activity for 30+ days or are past their close date. The bot finds this every Monday, fixes what is safe to fix, and puts everything else in front of a person.

| | Result |
|---|---|
| Pipeline flagged | $3.6M of $9.7M open (38%), shown per rep, each deal counted once |
| Data quality | 74.5% → 86.0% of records clean; records with an open finding 444 → 243 |
| Duplicates | 49/49 pairs found (100% recall, 100% precision), 0 same-name traps paired, 0 merges without a written `MERGE` |

**The principle:** the bot fixes a value by itself only when the change is formatting or adds a missing link, predictable and easy to undo. Anything that touches money, ownership or identity goes to a person.

| Check | Object | Action | Why it matters |
|---|---|---|---|
| State not a 2-letter code (`texas`, `Tx.`) | contact, company | **Auto-fix** when it maps to exactly one state | Territory reports split one state into four |
| Title casing / abbreviation (`vp field ops`) | contact | **Auto-fix** exact expansions and all-lower/all-upper values; mixed case left alone | Persona and seniority reporting, lead scoring |
| Name formatting (`dana`, `WHITFIELD `) | contact | **Auto-fix** all-lower/all-upper values and stray spaces (none found in HubSpot) | Personalized outreach looks broken |
| Contact at a customer's domain not linked to it | contact | **Auto-fix:** add the association when exactly one company has that domain | The CSM misses a buying signal |
| Duplicate contacts (same email after `+alias`, or same name, with nicknames, at the same company) | contact | **Review task** ending `Decision: ____` | Double outreach, inflated MQL counts |
| Closed Lost with no loss reason · open deal with no amount · stale (30+ days) · past close date | deal | **Review task**, one per deal listing all its issues | Win/loss analysis is blind and the forecast is wrong |
| Customer company with no owner | company | **Review task** | Renewal at risk: nobody calls |
| Missing email, lead source, title or industry | contact, company | Digest only, never guessed | Can't contact, attribute or segment |

**Review loop, inside HubSpot**
1. Each risky issue becomes one `[Hygiene]` task with the evidence, due in 7 days. A Supabase `hygiene_queue` row keyed by (record, issue) means a task is never created twice.
2. A person writes `Decision: MERGE` or `Decision: KEEP` on a duplicate task. Only the last `Decision:` line counts, and completing a task without a decision does nothing.
3. On the next run the bot merges `MERGE` pairs, marks `KEEP` as kept, treats a deleted task as rejected and never raises it again, and closes issues that have fixed themselves.
4. Every auto-fix and merge is logged to `hygiene_changes`. If a run plans more than 500 changes, or more than 40% of any object type, the safety brake stops it: nothing is written and Slack is told.

Tested end to end: decisions were written into 3 duplicate tasks through the HubSpot API to stand in for a reviewer (2 MERGE, 1 KEEP), and 1 stale-deal task was deleted. The next run made exactly 2 merges, marked 1 kept and 1 rejected, and did not recreate the deleted task.

![A [Hygiene] duplicate task in HubSpot with the reviewer's MERGE decision](docs/hygiene_task.png)

The weekly digest. The first run (top) cleared the backlog; the run after the review (bottom) merged the 2 approved pairs:

![The CRM hygiene digest in Slack](docs/hygiene_digest.png)

**How the stack fits:** Week 2 stops mess at intake (new leads are cleaned and routed). Week 3 cleans the backlog and keeps it clean weekly. Week 4's dashboard and health score depend on clean data.

**Scorecard** (`python src/validate_hygiene.py`, 19/19 checks pass), graded against the mess planted in `ANSWER_KEY.md`:

| Category | Found |
|---|---|
| Contact states · account states · titles (auto-fixed) | 74/74 · 89/89 · 74/74 |
| Loss reason · no amount · stale · past due · unowned customer (review tasks) | 40/40 · 3/3 · 31/31 · 17/17 · 7/7 |
| Missing email · lead source · title · industry (digest) | 8/8 · 21/21 · 30/30 · 15/15 |
| Duplicate pairs | 49/49, 0 false pairs, 0 of 5 same-name traps paired |
| Safety | every audited fix still live, no issue with two tasks, every merge has `MERGE` in its task |

**Missed and why:** nothing in the scored categories. Notes for honesty:
- The answer key plants 100 duplicate pairs, but only 49 reached HubSpot: its unique-email rule blocked the same-address variants at load time. 33 of the 49 can only be matched by name + company, which is why every merge needs a person.
- HubSpot's own domain association had already linked the 6 planted unlinked contacts on import. The bot linked 2 others.
- 7 planted title problems sit on contacts whose title is now empty. They are counted as missing titles.

**Volume:** the first run was a one-time backlog: 239 auto-fixes (163 states, 74 titles, 2 account links) and 130 tasks covering 147 issues. Later runs are small: run 2 changed nothing.

**Production notes:** "today" is the data's as-of date (2026-11-30); production would use the real date. Tasks are unassigned because the reps aren't HubSpot users; production would assign each task to its rep. The digest reuses the Week 2 webhook (`#lead-routing`); a real team would post it to `#revops`.

### Run it
```bash
python src/hygiene_bot.py --dry-run --no-slack   # print the plan, write nothing
python src/hygiene_bot.py                        # fix, sync the review queue, post the digest
python src/validate_hygiene.py                   # the scorecard
python src/hygiene_bot.py --reset                # archive the bot's tasks and merged survivors, then: python src/load_hubspot.py
```
It runs every Monday at 08:00 UTC from [.github/workflows/hygiene.yml](.github/workflows/hygiene.yml), and can also be started by hand. Credentials come from the repository secrets `HUBSPOT_TOKEN`, `SUPABASE_DB_URL` and `SLACK_WEBHOOK_URL`, and no step prints them.

## Week 4: pipeline dashboard and customer health score
**$684k of ARR renews in the next 120 days at accounts whose health score is red.** The dashboard opens on that number, then gives the CSMs a call list: the 10 accounts ranked by ARR at risk per day left, each with its renewal date, the biggest drag on its score, High/Urgent tickets, last CSAT, CSM and a rule-based next step.

**[Open the live dashboard](https://johnyutech.github.io/revops-portfolio/dashboard/)**: one page, a segment filter that scopes every number (and is kept in the link), hover tooltips, a table view under each chart, and light and dark mode.

![Tiles, this week's summary and the renewal call list](docs/dashboard_health.png)

![Pipeline by close month split into healthy and needs-cleanup, and reps vs the rest of their segment](docs/dashboard_pipeline.png)

**What's on the page** (as of Nov 30, 2026):

| Question | Answer |
|---|---|
| Which renewals need a call? | 10 red accounts, $684k ARR, renew by Mar 30, 2027; 2 more are on a yellow watch list |
| Are we keeping revenue? | Gross revenue retention 91.8% over 12 months (30 of 213 accounts churned, 14.1% logo churn). Of the ARR up for renewal, 97.4% was kept across 2025 and 90.5% in Q3 2026. That gap comes from a few large losses, not a proven trend (see [Revenue Retention Analysis](#revenue-retention-analysis)) |
| How much pipeline can we trust? | $6.02M of $9.67M open. $3.65M in 31 deals has had no activity for 30+ days, and 17 of those are past their close date |
| Who converts? | Priya Raman +29 pts and Derek Holloway −25 pts vs the rest of their segment, both outside chance; the Enterprise reps' gaps are within chance |
| Why do we lose? | No Decision / Status Quo leads; 40 losses (13%) have no reason recorded |
| Is Q4 on track? | $1.02M booked to Nov 30 vs $1.70M in all of Q4 2025, with December still to come |

What's deliberately left out: no stage-weighted forecast (deal stages here are synthetic and closed deals keep no stage history), no invented coverage target, and no loss reasons by rep or segment (the reasons are random in this data). The net revenue retention figure is labelled a seat-based proxy, because the data keeps current ARR only.

**Customer health score (0–100)**, recomputed monthly for every account from usage and support data:

| Part | Points | Full points at | Why it matters |
|---|---|---|---|
| Seat utilization (active users / seats) | 30 | 80%+ | Unused seats get cut at renewal, or the whole contract does |
| Usage trend (active users vs a quarter earlier) | 30 | no decline | The decline shows up 60–90 days before a churn decision |
| Feature adoption (dispatch board, mobile app, route optimization) | 20 | 70%+ | Accounts using one feature are easy to replace |
| Support (High/Urgent tickets, volume, CSAT, last 90 days) | 20 | no strain | Frustration a CSM can act on |

Green is 70+, yellow 50–69 and red below 50. Usage carries 80% of the weight because tickets are sparse here: the median account files 1 a quarter, and only 89 of 225 accounts had a rated ticket.

**Scorecard** (`python src/validate_week4.py`, 18/18 checks pass):

| Check | Result |
|---|---|
| Pipeline patterns vs `ANSWER_KEY.md` | the view reproduces every planted number: Partner 45% vs 27% win rate and 26 vs 45 days to win; segment deal size and cycle; all 8 reps' win rates; 2025 bookings by quarter (Q4 38%) |
| Strong and weak rep | the planted pair are the two extremes vs the rest of their segment |
| Sliding accounts | 10/10 red, 0 of 240 other active accounts red |
| Planted churn signal | 48/50 churned accounts red in the last full month before churning; 38/50 red 2+ months before |
| Dashboard vs independent SQL | active ARR, red ARR renewing in 120 days, open and needs-cleanup pipeline, and 12-month GRR on the published page all match plain SQL on the raw tables; the segment views add up to the total |

**How it's built:** `supabase/migrations/0004_analytics.sql` adds two views, `v_deal_facts` (one row per deal with rep, cycle days and close quarter) and `v_account_health` (latest score per active account with ARR, renewal, AE and CSM), and the `account_health` table. `src/gtm_metrics.py` holds the retention, renewal and pipeline definitions, with unit tests. `src/build_dashboard.py` writes one self-contained HTML page with plain SVG, no chart library and no external requests. Every account in the data is fictional.

**Tableau version:** `python src/export_tableau.py` writes the same data to CSVs in [tableau/](tableau/), and [tableau/BUILD_GUIDE.md](tableau/BUILD_GUIDE.md) gives the calculated fields, sheet-by-sheet build and a table of numbers the workbook must match.

**Runs every week:** [.github/workflows/weekly_refresh.yml](.github/workflows/weekly_refresh.yml) runs every Monday at 08:30 UTC, after the hygiene bot. It rescores every account, rebuilds the page and runs the validator. If any check fails it stops, so a bad number is never published. When the data changed it commits the new page and GitHub Pages republishes it; when nothing changed it skips the commit. Then `src/renewal_alert.py` posts the red renewals to Slack for the CSMs, most urgent first, with ARR, days left, the reason, the CSM and a link back to the dashboard. The dataset is a frozen snapshot, so the numbers stay the same week to week; on live data the same job would track real changes.

**Honest caveat:** this dataset plants a 3-month usage decline before every churn, and the score measures exactly that decline. So the backtest shows the score recovers the planted signal, not how it would do on real customers: 83 of 83 red account-months with 3 months of follow-up churned within 3 months, which real data would never give. The thresholds were also chosen after comparing the 10 sliding accounts with the rest of the base. In production the weights would be tuned on real churn history, held out by time, and the score refreshed every week after the usage sync.

### Run it
```bash
python src/health_score.py      # score every account-month into account_health
python src/validate_week4.py    # check the views and the score against ANSWER_KEY.md
python src/build_dashboard.py   # write docs/dashboard/index.html (skipped when nothing but the date would change)
python src/renewal_alert.py --dry-run   # print the Slack renewal alert without posting it
```

## Week 5: conversation intelligence
**5 accounts are green on the Week 4 health score but told their CSM something that puts a renewal at risk** (a champion leaving, a budget freeze, a competitive evaluation): $994k of ARR the usage-based score can't see. The pipeline reads every sales and CSM conversation into a fixed schema, puts the result on the HubSpot deal or company, and the weekly Slack digest leads with what it found.

```mermaid
flowchart LR
    S[spec.py<br/>seeded plan, tied to<br/>real deals and accounts] --> W[Claude Code subagents<br/>write 100 transcripts]
    W --> C[(Supabase<br/>conversations)]
    C --> X[extract_insights.py --export<br/>redact phones and emails,<br/>skip cached hashes]
    X --> R[Claude Code subagents<br/>read each transcript<br/>blind to the plan]
    R --> V[extract_insights.py --ingest<br/>Pydantic schema, type rules,<br/>verbatim quotes, 1 retry]
    V --> I[(conversation_insights<br/>+ views)]
    I --> H[crm_writeback.py<br/>rl_ai_* fields, tasks,<br/>drafted CSM notes]
    I --> E[eval_extraction.py<br/>EVAL.md]
    I --> N[insights_report.py<br/>INSIGHTS.md]
    I --> D[voc_digest.py<br/>weekly Slack digest]
    L[labeling/index.html<br/>20 blind human labels] --> E
```

![A HubSpot deal with the AI conversation fields](docs/hubspot_ai_deal.png)

![The Voice of the Customer digest in Slack](docs/slack_voc_digest.png)

**What it found** ([INSIGHTS.md](INSIGHTS.md), as of Nov 30, 2026):

| Question | Answer |
|---|---|
| Why do we lose? | Competitors 12 of 32 lost deals ($625k), the missing customer SMS ETA texts 7 ($766k), price 5 ($117k) |
| Can we trust the CRM loss reason? | It disagrees with the call on 5 lost deals and is blank on 4, so picklist reporting undercounts competitors and integration effort |
| What do customers object to? | Price leads in SMB (57% of calls); Mid-Market is split between integration effort (56%) and SMS ETAs (52%); Enterprise between SMS ETAs (50%) and integration effort (40%) |
| How do we do against competitors? | 0 of 8 against Truvane; 3 of 7 against Crewmetric, level with the 33% with no competitor. Small n, directional |
| What predicts churn? | Mobile app offline sync came up with 76% of churned or high-risk accounts vs 21% of the rest. 6 active accounts raising it ($490k) renew in the next 120 days |
| What doesn't matter? | The time-off calendar request: 31% of won and 31% of lost deals |

**Accuracy** ([EVAL.md](EVAL.md)). The reader recovered what was planted: objections on sales calls P 0.94 / R 1.00, competitors under evaluation 1.00 / 1.00, churn risk 93% exact, and every trap (a former vendor isn't a live competitor, an angry customer whose issue was fixed is low risk, all 5 hidden-risk accounts flagged). The section on blind human labels is filled in from `data/conversations/labels.json`, 20 conversations labeled without seeing the plan or the AI's answers.

**Two things I got wrong and changed, both disclosed in EVAL.md.** Loss driver first scored 0.62: on deals lost to a competitor, the reader gave the reason the customer chose it (price, a missing feature) instead of "competitor". The reports now count a lost deal with a competitor under evaluation as lost to that competitor, the CRM picklist's definition (0.97). Next time it's two fields. And my summary check counted the period in "Inc." as a sentence end, which rejected 6 good answers until I fixed it.

**Write-back to HubSpot**, built so a rep can trust it:
- AI values go only into `rl_ai_*` properties in their own "AI conversation insights" group: primary objection, competitor, sentiment, churn risk, last summary, plus a source field naming the conversation, model, prompt version and date. A field a person has edited in HubSpot is never overwritten, and every write is logged with its before and after value in `crm_writeback_log`.
- Objection, competitor and churn risk below 0.6 confidence aren't written: they become an `[AI review]` task.
- A task per agreed next step with owner and due date, only for open deals and active customers with a conversation in the last 45 days, at most 25 open AI tasks, newest first.
- Every active high-risk account gets a drafted follow-up email as a note, marked `[AI draft — not sent]`, built from its real tickets, usage drop and renewal date.
- Idempotent: a second run wrote 0 values, created 0 tasks and attached 0 notes.

<details><summary>Example drafted CSM follow-up</summary>

```
Subject: Following up on offline sync in the mobile app

Hi Crystal,

Thanks for the candid conversation on September 17. I heard that work your techs complete offline isn't syncing reliably, and I don't want that to keep costing your team time.

Your recent tickets, so we're looking at the same list:
- Configuring job checklists (ticket tkt_01316, opened Oct 16)

I can also see active technicians in Routelark went from 77 to 32 over the last quarter. That usually means crews are going back to workarounds, so fixing this comes first.

Your renewal is on March 10, 2027. Before then I'd like to book 30 minutes with you and our product lead to walk through the fix and a timeline you can hold us to. Does Tuesday or Thursday next week work?

Best,
Ethan Cho
```
</details>

**How the data was made.** `src/conversations/spec.py` decides every planted fact up front with a fixed seed: 60 sales calls on real lost, won and open deals (partner-sourced ones warmer), 40 support and CSM conversations on real accounts, churned accounts showing risk 60–90 days before churning. Three objections vary by segment, two fictional competitors (Truvane, Crewmetric) show up mostly in lost deals, and offline sync is the churn theme. It also plants traps: wrong and blank CRM loss reasons, green accounts with hidden risk, angry customers who aren't leaving, and a feature request planted at the same rate in won and lost deals as a control. The answers are in the Week 5 section of [ANSWER_KEY.md](ANSWER_KEY.md).

**Honest notes.**
- **No API.** Claude Code subagents on my subscription wrote the transcripts and did the extraction, through files the scripts export and ingest. The pipeline is built the same way an API version would be (schema, retry, content-hash cache keyed by model and prompt version, run log), but there is no per-call cost. The run log records 540,974 subagent tokens for reading all 100 conversations.
- **Same model family on both sides.** Claude wrote the conversations and Claude read them, so the scores are an upper bound. Real Gong or Zoom transcripts are messier. That's why the human labels matter.
- **Small samples.** 32 lost deals and 8 head-to-heads with each competitor support directional conclusions only.
- **The transcripts reuse phrases.** Five separately written conversations contain "sometimes it shows up four hours later". Real customers would describe the problem in more varied ways.

### Run it
```bash
python src/generate_conversations.py --load        # plan -> spec.json, ANSWER_KEY section, load transcripts to Supabase
python src/extract_insights.py --export DIR        # task files for conversations not yet in the cache
#   (Claude Code subagents write DIR/<id>.json from each task file)
python src/extract_insights.py --ingest DIR        # validate, store, and queue retries; --status shows the runs
python src/label_tool.py                           # labeling/index.html for the 20 blind labels
python src/eval_extraction.py                      # EVAL.md
python src/insights_report.py                      # INSIGHTS.md
python src/crm_writeback.py --dry-run              # print the HubSpot plan; drop --dry-run to write
python src/voc_digest.py --dry-run                 # print the Slack digest; it also runs every Monday in weekly_refresh.yml
```

## Revenue Retention Analysis
**We lost $1.78M of ARR in 12 months, and three customers were 54% of it.** SMB has the worst net retention (88.1%), but Mid-Market and Enterprise are 88% of the dollars lost. So the recommendation isn't to move CSMs to SMB. It's to start every $250k+ renewal 120 days out, beginning with 15 named accounts ($1.68M) that show risk now.

**Start here: [the one-page memo](analysis/retention/MEMO.md)**, written for a VP of Customer Success.

![SMB has the lowest NRR, but Mid-Market and Enterprise are 88% of the dollars lost](docs/retention/nrr_by_segment.png)

| Output | What it is |
|---|---|
| [MEMO.md](analysis/retention/MEMO.md) | Finding, dollars, recommendation and caveats on one page |
| [ACTION_LIST.md](analysis/retention/ACTION_LIST.md) | The 15 renewals to work now, with owner, next step and due date |
| [EXEC_QUESTIONS.md](analysis/retention/EXEC_QUESTIONS.md) | Ten questions a CRO would ask, including the ones this data can't answer |
| [analysis/retention/](analysis/retention/) | One SQL file per question, with the metric defined at the top |
| [docs/retention/](docs/retention/) | [Cohort heatmap](docs/retention/cohort_heatmap.png), [ARR waterfall](docs/retention/arr_waterfall.png) and [NRR by segment](docs/retention/nrr_by_segment.png) |

**How it's built:** the data holds only current ARR per account, so `supabase/migrations/0006_retention.sql` adds a view, `arr_movements`, that rebuilds opening, new, expansion and churned ARR from seat history and contract dates. Views for the waterfall, GRR/NRR, cohorts and cuts sit on top of it. No stored data was added or changed.

**One definition of retention:** GRR (91.8%) and NRR (95.8%) use the same basis as the Week 4 dashboard. Using signed deal amounts where they exist would give 95.5% NRR, because price changes at renewal don't show in seats; [07_nrr_basis_bridge.sql](analysis/retention/07_nrr_basis_bridge.sql) explains the gap.

**Checks** (`python src/validate_retention.py`, 25/25 pass): in all 9 quarters the waterfall adds up, starts where the last quarter ended and matches a separate rebuild from the raw tables. Ending ARR matches the accounts table for all 300 customers, GRR and NRR match the published dashboard, the accounts match `ANSWER_KEY.md`, and the headline numbers in the memo match the database.

**Honest caveat:** this data has no contraction, assigns expansion at random and sets churn odds by segment only. [What looks unrealistic](analysis/retention/EXEC_QUESTIONS.md#what-looks-unrealistic-in-the-data) lists every limit I found.

### Run it
```bash
python src/load_supabase.py            # applies all migrations, but also reloads the seed tables
                                       # (to add only the views, run 0006_retention.sql in the Supabase SQL editor)
python src/health_score.py             # needed after a reload: the action list reads the health score
python src/run_retention.py            # print every query's result (or: run_retention.py q07)
python src/build_retention_charts.py   # redraw docs/retention/*.png
python src/validate_retention.py       # reconcile everything; exit code 1 if any check fails
```

## Repo layout
```
COMPANY.md       fictional company, pricing, ICP, segments
ANSWER_KEY.md    planted patterns and mess, with record IDs (generated)
data/            generated CSVs (committed for BI tools) + hubspot_subset.csv; conversations/ (transcripts, spec, labels)
labeling/        blind labeling page and GUIDE.md (Week 5)
supabase/        SQL migrations (0001 data model, 0002 lead routing, 0003 hygiene, 0004 analytics, 0005 conversations, 0006 retention)
src/             generate_data.py, load_supabase.py, load_hubspot.py, validate.py, hubspot.py (API client)
                 build_workflow.py, setup_n8n.py, simulate_leads.py, validate_routing.py (Week 2)
                 hygiene_bot.py, hygiene/ (rules, checks, queue, digest), validate_hygiene.py (Week 3)
                 health/ (score), health_score.py, gtm_metrics.py (retention, renewals, pipeline),
                 build_dashboard.py, dashboard_template.html, renewal_alert.py, export_tableau.py, validate_week4.py (Week 4)
                 conversations/ (spec, schema, prompt, redaction, metrics, write-back rules), generate_conversations.py,
                 extract_insights.py, label_tool.py, eval_extraction.py, insights_report.py, crm_writeback.py, voc_digest.py (Week 5)
                 run_retention.py, build_retention_charts.py, validate_retention.py (revenue retention)
analysis/        retention/ (memo, action list, executive questions, SQL)
tests/           pytest unit tests for the hygiene, health score, GTM metric and conversation logic
.github/         workflows/hygiene.yml (weekly hygiene run), weekly_refresh.yml (weekly health score, dashboard, renewal alert and VoC digest)
tableau/         CSV extracts and BUILD_GUIDE.md for the Tableau Public version
docs/            screenshots, and dashboard/index.html (the Week 4 dashboard, served by GitHub Pages)
n8n/             lead_routing.json (workflow), code/ (JavaScript nodes), sql/ (queries), start.sh
run_all.py       one command for the whole pipeline
```

## Roadmap
| Week | Build | What it uses from this data |
|---|---|---|
| **1** | Data foundation ✅ | — |
| **2** | ✅ **n8n lead-routing workflow:** score and assign new leads to the right AE by segment and account match, then notify the rep | Unassigned leads (`owner_id` null), `company_employees`, `lead_source`, leads at existing customer domains |
| **3** | ✅ **CRM hygiene bot:** find and fix duplicates, missing fields, stale deals and format drift in HubSpot, and post a weekly digest | The planted mess, scored against `ANSWER_KEY.md` |
| **4** | ✅ **Pipeline dashboard + customer health score** (code dashboard now; Tableau version next): win rates, cycle time, rep performance and seasonality, plus a usage + ticket + CSAT health score that flags at-risk renewals | Opportunities, usage and tickets. The answer key lists 10 at-risk accounts the score should catch |
| **5** | ✅ **Conversation intelligence:** read sales and CSM conversations into a strict schema, write objections, competitors, sentiment, churn risk, next-step tasks and drafted follow-ups back to HubSpot, measure accuracy, and post a weekly Voice of the Customer digest | 100 synthetic transcripts tied to real deals, accounts and tickets; the Week 4 health score; `ANSWER_KEY.md` |
