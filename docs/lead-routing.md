# Lead routing in n8n

[← Back to the README](../README.md)

An [n8n](https://n8n.io) workflow ([n8n/lead_routing.json](../n8n/lead_routing.json)) routes leads from two entry points:
- **Web form:** a webhook receives a lead and routes it immediately.
- **Backlog sweep:** every 15 minutes (or on demand), any contact with no owner and no routing history is picked up and routed.

![The lead-routing workflow in the n8n editor](n8n_workflow.png)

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
| Routing time | median 0.2 s from form post to assigned rep. This isn't speed to lead, which needs the rep's first touch and isn't recorded |

What `#lead-routing` shows: a summary after each backlog sweep, then one message per lead with the rep (and CSM, for customers), the reason and how the score was built.

![Lead notifications in the #lead-routing Slack channel](slack_lead_routing.png)

## Run it
Prerequisites: [the data](data-foundation.md#how-to-run) loaded, Node 24 (`brew install node@24`) and a Slack [incoming webhook](https://api.slack.com/messaging/webhooks) URL in `.env` as `SLACK_WEBHOOK_URL` (optional; routing works without it).

```bash
mkdir -p .n8n-runtime && (cd .n8n-runtime && echo '{"name":"routelark-n8n-runtime","private":true}' > package.json && PATH="/opt/homebrew/opt/node@24/bin:$PATH" npm install n8n@2)
python src/setup_n8n.py          # HubSpot properties, n8n credentials from .env, import + publish the workflow
n8n/start.sh                     # n8n on http://localhost:5678
curl -X POST http://localhost:5678/webhook/sweep-backlog   # route the backlog now
python src/simulate_leads.py     # 30 test web-form leads
python src/validate_routing.py   # check every decision
```

The workflow's code and SQL live as plain files in [n8n/code](../n8n/code) and [n8n/sql](../n8n/sql), and [src/build_workflow.py](../src/build_workflow.py) assembles them into the workflow JSON, so every change is reviewable in git. Credentials are created inside n8n from `.env` and are never stored in the exported workflow.
