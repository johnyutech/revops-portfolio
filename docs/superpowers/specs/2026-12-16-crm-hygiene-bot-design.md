# Week 3: CRM hygiene bot — design

Status: approved approach, revised after two rounds of expert review · 2026-12-16

## Intent
A bot that keeps Routelark's HubSpot clean the way a RevOps team would: it fixes what is safe to fix on its own, puts anything risky in front of a person, and posts a weekly digest. The story it tells is **"protects the forecast and the renewal book"**, not "cleans fields": the digest and README lead with the dollars of pipeline that can't be trusted.

It is a portfolio piece for GTM automation, sales analyst and CS roles, so it has to be **measurably and honestly right**: findings are scored against the mess planted in `ANSWER_KEY.md` (how much it caught, how often it was wrong, and what it missed and why).

## Goals
- Find every planted problem that exists in HubSpot, in the categories of `ANSWER_KEY.md` → "Planted mess".
- Auto-fix only changes that are formatting or additive, predictable and easy to undo.
- Send judgment calls (duplicates, money fields, ownership) to a human review queue **inside HubSpot**, as tasks.
- Merge duplicates only after an explicit written "MERGE" decision.
- Post a weekly Slack digest that leads with pipeline dollars at risk.
- Run weekly in the cloud (GitHub Actions), not on the laptop.
- A validator produces an honest scorecard: before/after, recall and precision per answer-key category, must-not-flag traps, and the misses explained.

## Non-goals
- Enrichment from outside sources (missing industry, employee counts): flagged, never guessed.
- Fixing Supabase base tables: Supabase stays the raw seed.
- A UI: HubSpot tasks and Slack are the UI.
- Contact owner assignment: Week 2 routing does that.
- Checks beyond the answer key (lifecycle mismatches, unlinked deals): considered and dropped; the first finds Week 2 side effects, the second finds 0 because every deal is loaded with a company.
- An `--undo` command, a per-rep scorecard, auto-closing HubSpot tasks.

## Anti-goals (failure even if it "works")
- Merging two different people. No merge without `Decision: MERGE` written by a person.
- Overwriting a value a human typed with a guess (inventing a loss reason, close date or amount).
- Mangling valid values (`VP` → `Vp`, `HVAC` → `Hvac`, `de la Cruz` → `De La Cruz`).
- Creating the same review task twice, or a bulk write nobody expected (see safety brake).
- Double-counting a deal in the dollar headline.
- Printing or committing secrets; the repo and Actions logs are public.

## Approaches considered
| | Approach | Trade-off |
|---|---|---|
| A | n8n workflow with Slack Approve buttons | Consistent with Week 2, but buttons need a public tunnel to the laptop, matching logic is hard to test in n8n, and it shows the same skill twice |
| **B (chosen)** | **Python bot; review queue as HubSpot tasks; weekly GitHub Actions run; Slack digest** | Approval lives in the CRM, runs with the laptop off, logic is plain tested Python and scorable against the answer key |
| C | Python engine scheduled by n8n | Same as B plus a moving part (n8n calling Python on the laptop) with no visible benefit |

Chosen by John: **B**, with the "safe fixes + review queue" policy. Revisions below were agreed after a GTM-ops practitioner review, a hiring-manager review, and a fresh RevOps-leader + builder review of the proposed changes.

## The principle
Auto-fix what is reversible and has a small blast radius (formatting, adding a missing link). Anything touching money, ownership or identity goes to a person.

## What the bot checks, and what it does

Scope: every company, contact and deal in HubSpot (561 companies, 500 deals, ~690 contacts: the Week 1 subset plus contacts routed in Week 2). "Today" is the data's as-of date (`AS_OF = 2026-11-30`); a production version would use the real date.

| Check | Object | Data source | Action | Why it matters |
|---|---|---|---|---|
| State not a 2-letter code (`texas`, `Tx.`, `New York`) | contact, company | HubSpot `state` | **Auto-fix** when the value maps to exactly one state; otherwise leave it and count "needs a human" | Territory and routing reports split one state into four |
| Title casing / abbreviation | contact | HubSpot `jobtitle` | **Auto-fix** only exact expansion-map hits (`vp field ops` → `VP of Field Operations`) or all-lower / all-upper values (title-cased with an acronym list: VP, HVAC, IT, COO…); mixed case left alone | Persona and seniority reporting, lead scoring |
| Name formatting (`dana`, `WHITFIELD `) | contact | HubSpot `firstname`, `lastname` | **Auto-fix** only all-lower / all-upper values and stray whitespace; particles and `Mc`/`O'` handled | Personalised outreach looks broken |
| Contact at a customer's domain not linked to that company | contact | HubSpot `email`, `website`, associations | **Auto-fix** (add the association) only when exactly one company has that domain and the email isn't a personal mailbox | CSM misses a buying signal; the person gets routed as a new lead |
| Duplicate contacts | contact | HubSpot | **Review task** with `Decision: ____` | Double outreach, inflated MQL counts |
| Closed Lost deal with no loss reason | deal | HubSpot `closed_lost_reason` | **Review task** for the deal | Win/loss analysis is blind |
| Open deal with no amount | deal | HubSpot `amount` | **Review task** for the deal | Pipeline and forecast are understated |
| Stale open deal (no activity 30+ days) | deal | HubSpot `rl_last_activity_date` | **Review task** for the deal | Forecast counts deals nobody is working |
| Open deal with close date in the past | deal | HubSpot `closedate` | **Review task** for the deal | Forecast counts deals that already slipped |
| Customer company with no owner | company | Supabase `accounts.owner_id` | **Review task** for the company | Renewal at risk: nobody calls |
| Company missing industry | company | Supabase `accounts.industry` (not in HubSpot) | Digest only | Segmentation and ICP reporting |
| Contact missing email / lead source / title | contact | HubSpot | Digest only (counts + a few examples) | Can't contact, attribute or score |

Deal issues are combined: **one task per deal** listing all of its issues (e.g. stale + past close date). The rep's name comes from Supabase `opportunities.owner_id` (HubSpot records have no owner; reps aren't HubSpot users).

### Duplicate matching
1. **Email:** same address after lowercasing, trimming and stripping `+alias`.
2. **Name + company:** same full name after nickname canonicalization (Bob → Robert, a small map) **and** same company (domain, or company name for a personal-mailbox email).

Survivor: the record with a company email, otherwise the oldest (lowest `supabase_id`).

Context for the scorecard: the answer key plants 100 duplicate pairs, but only 49 are in HubSpot (20 nickname, 16 `+alias`, 13 personal email). HubSpot's unique-email rule blocked the same-address variants at load time — the CRM's own constraint prevented a class of mess. So 33 of the 49 can only be found by name + company, which is why every merge is human-reviewed.

## Review queue
- **Tasks:** subject `[Hygiene] <issue> — <record> (<rep>)`, body with the evidence and what a decision does, due date = run date + 7 days (`hs_timestamp`), associated with the records (task→contact 204, task→deal 216, task→company 192). Unassigned in HubSpot; production would make reps HubSpot users and assign them.
- **Duplicate tasks** end with a line `Decision: ____`. The bot strips HTML from `hs_task_body` and reads only that line: `MERGE` merges, `KEEP` closes it as not a duplicate, anything else does nothing and shows as "needs a decision" in the digest. Completing a task without a decision never merges.
- **`hygiene_queue`** (Supabase) is keyed by (record, issue type), so a task is created once. Each run:
  - duplicate with `MERGE` → merge into the survivor, mark `merged`;
  - `KEEP` → mark `kept`;
  - other task completed → mark `resolved`; if the problem is still there next run, the digest shows it as "reopened";
  - task no longer returned by HubSpot (deleted) → mark `rejected` with a timestamp; never raised again;
  - problem gone on its own → mark `no_longer_needed` (the HubSpot task is left alone) and count it in the digest.
- **Volume:** the first run is a one-time backlog (~100 tasks: ~49 duplicates, ~40 loss reasons, stale/past-due deals, unowned customers). A steady week should be under 15; the README says so.

## Safety brake
Before writing, the bot counts planned auto-fixes. If they exceed `--max-changes` (default 500) or 40% of any object type, it writes nothing, posts "safety brake: N planned changes, nothing written" to Slack and exits non-zero. The first backfill is sized to fit under the default.

## Audit
Every auto-fix and merge writes a row to Supabase `hygiene_changes` (run id, object, record id, property, before, after, time). Together with HubSpot's own property history this is the trail; there is no undo command. `hygiene_runs` records each run's counts and score so the digest can show the change since last week.

## Weekly digest (Slack)
```
🧹 CRM hygiene — week of Dec 14
$1.9M of $4.6M open pipeline (41%) can't be trusted: stale or past its close date (+3 deals with no amount)
  Derek Holloway $520k · Marcus Bell $410k · …
Review queue: 96 open (12 new · 4 resolved · 2 reopened · 3 need a MERGE/KEEP decision)
Merged after review: 3 duplicate pairs
Auto-fixed: 214 (states 120 · titles 70 · names 14 · account links 10)
Data quality: 91.4% clean records (↑ 6.2 pts)
Still missing: 39 contact emails · 15 company industries
```
Each deal is counted once in the dollar line.

## Runs
- `python src/hygiene_bot.py` — scan, execute decided reviews, auto-fix, sync the queue, post the digest.
- Flags: `--dry-run` (no writes anywhere, prints the plan), `--no-slack`, `--max-changes N`.
- `.github/workflows/hygiene.yml` — weekly cron (Monday 08:00 UTC) and a manual button. Repository secrets: `HUBSPOT_TOKEN`, `SUPABASE_DB_URL`, `SLACK_WEBHOOK_URL`.
- `python src/validate_hygiene.py` — the scorecard.

## Scorecard (validator)
- Per answer-key category: items in HubSpot, found, missed, false flags → recall and precision. Duplicates are scored from `hygiene_queue` (merged contacts disappear from HubSpot). A value found but left for a human still counts as found.
- Must-not-flag traps from existing data: same-name contacts at different companies must never be paired.
- Before/after: the open-findings count and data-quality score at the first run vs now; auto-fixes visible in HubSpot; every write has a `hygiene_changes` row; no task created twice; no merge without `MERGE`.
- A short "what it missed and why" section. Precision is only presented for duplicates and account links (100% on state formatting is not an achievement).
- Success bar: ≥ 95% recall on auto-fix categories, ≥ 90% recall and ≥ 95% precision on duplicates, 0 traps flagged, 0 duplicate tasks, 0 merges without `MERGE`.

## Decisions (builder's calls, correct any)
- **Fix HubSpot only, log to Supabase.** HubSpot is the system being cleaned; Supabase is the seed.
- **Reset story (verified 2026-12-16 with throwaway contacts):** a merge keeps the primary's `supabase_id`, moves the other email to `hs_additional_emails`, and returns a **new** HubSpot id for the survivor. Re-upserting the merged-away contact then fails with 409 "Contact already exists". So `hygiene_bot.py --reset-merges` archives each merged survivor (from `hygiene_queue`), after which `load_hubspot.py` re-creates both records. The bot stores the survivor's new id after every merge.
- **Same rules, two implementations:** the Python normalizer mirrors Week 2's JavaScript maps (titles, states, acronyms). No cross-language parity test.
- **Slack:** reuse the Week 2 webhook (`#lead-routing`); the README notes a real team would use `#revops`.
- **README Week 3 section:** headline + three numbers (pipeline $ flagged, data quality before → after, duplicate recall/precision with 0 unapproved merges), the rule table with "why", "How the stack fits" (Week 2 stops mess at intake → Week 3 cleans the backlog → Week 4 dashboard and health score rely on clean data), the scorecard, a HubSpot task screenshot, a digest screenshot.

## Left to the builder
- Exact nickname, state and acronym lists; task wording; migration column details.
- How many example records the digest lists per "still missing" line.
- Effort estimate from review: about 1.5 days. If time is short, trim digest polish and examples first; never skip the merge test.
