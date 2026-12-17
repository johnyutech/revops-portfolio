# Week 3: CRM hygiene bot — design

Status: draft for approval · 2026-12-16

## Intent
A bot that keeps Routelark's HubSpot clean the way a RevOps team would: it fixes what is safe to fix on its own, puts anything risky in front of a person, and posts a weekly digest. It is a portfolio piece for GTM automation, sales analyst and CS roles, so it has to be **measurably right**: its findings are scored against the mess planted in `ANSWER_KEY.md` (how much it caught, and how few clean records it flagged).

## Goals
- Find every planted problem that exists in HubSpot, in the categories of `ANSWER_KEY.md` → "Planted mess".
- Auto-fix only changes that are formatting or additive and can't lose information.
- Route risky or judgment calls (duplicates, missing deal data) to a human review queue **inside HubSpot**, as tasks.
- Execute approved merges on the next run.
- Post a weekly Slack digest (same webhook as Week 2, see Decisions) with what was fixed, what is waiting for review and a data-quality score.
- Run weekly in the cloud (GitHub Actions), not on the laptop.
- A validator scores recall and precision per category against the answer key and checks fixes landed in HubSpot.

## Non-goals
- Data enrichment from outside sources (missing industry, employee counts): flagged, never guessed.
- Fixing Supabase base tables. Supabase stays the raw seed so the demo can be reset (see Decisions).
- A UI. HubSpot tasks and Slack are the UI.
- Owner assignment for contacts: Week 2 routing already does that.

## Anti-goals (failure even if it "works")
- Merging two different people. Merges are permanent in HubSpot, so no merge without a completed review task.
- Overwriting a value a human typed with a guess (e.g. inventing a loss reason or close date).
- Re-creating the same review task every week, or spamming Slack.
- Printing or committing secrets; the repo is public and Actions logs are public.

## Approaches considered
| | Approach | Trade-off |
|---|---|---|
| A | n8n workflow with Slack Approve buttons | Consistent with Week 2, but buttons need a public tunnel to the laptop, matching logic is hard to test in n8n, and it shows the same skill twice |
| **B (chosen)** | **Python bot; review queue as HubSpot tasks; weekly GitHub Actions run; Slack digest** | Approval lives in the CRM, runs with the laptop off, logic is plain tested Python and scorable against the answer key |
| C | Python engine scheduled by n8n | Same as B plus a moving part (n8n calling Python on the laptop) with no visible benefit |

Chosen by John: **B**, with the "safe fixes + review queue" policy.

## What the bot checks, and what it does

Scope: every company, contact and deal currently in HubSpot (all 561 companies, all 500 deals, ~700 contacts: the Week 1 subset plus contacts routed in Week 2).

| Check | Object | Action |
|---|---|---|
| State not a 2-letter code (`texas`, `Tx.`, `New York`) | contact, company | **Auto-fix** to the code when the mapping is unambiguous |
| Title casing / abbreviation (`vp field ops`, `OPERATIONS MANAGER`) | contact | **Auto-fix** with the same expansion map as Week 2 intake, plus title case |
| Name formatting (`dana`, `WHITFIELD `) | contact | **Auto-fix**: trim, title case (keeps `O'Connell`, `McDonald`) |
| Contact at a customer's domain not associated with that company | contact | **Auto-fix**: add the association (additive) |
| Duplicate contacts | contact | **Review task** "Possible duplicate", linked to both contacts. Completing it = approve merge into the older record |
| Closed Lost deal with no loss reason | deal | **Review task** for the deal's rep to fill it in |
| Open deal with no amount | deal | **Review task** |
| Stale open deal (no activity 30+ days) | deal | **Review task**, grouped: one task per deal |
| Open deal with close date in the past | deal | **Review task** |
| Customer company with no owner | company | **Review task** |
| Company missing industry | company | Flag in digest only |
| Contact missing email / lead source / title | contact | Flag in digest only (counts + top examples) |

Duplicate matching (contacts), in order of confidence:
1. **High:** same email after lowercasing, trimming and stripping `+alias`.
2. **Medium:** same full name after nickname canonicalization (Bob → Robert, etc.) **and** same company (domain or company name), including a personal-mailbox email.

Pairs are always (older record ← newer record); the older (lower `supabase_id`) survives.

"Today" for staleness and past close dates is the data's as-of date (`AS_OF = 2026-11-30` in `src/config.py`), so results match the answer key regardless of when the bot runs.

## Review queue lifecycle
- One HubSpot task per issue, subject prefixed `[Hygiene]`, body explaining the evidence and what approval does. Tasks are unassigned in HubSpot (the reps aren't HubSpot users); the rep's name is in the subject.
- A Supabase table `hygiene_queue` remembers each issue (type, record ids, task id, status) so a task is created **once**.
- Each run reads the status of open tasks:
  - **Completed duplicate task** → merge the newer contact into the older one, mark `merged`.
  - **Completed deal/company task** → mark `resolved` (the human fixed it in HubSpot); if the problem is still there next run, it reappears as a new finding in the digest, not a new task.
  - **Task deleted** → mark `rejected`; never re-raised for the same records.
- If the problem disappears on its own (someone fixed it), the task is closed by the bot with a note.

## Audit and reversibility
Every auto-fix writes a row to Supabase `hygiene_changes` (run id, object, record id, property, before, after, time). Running with `--undo <run_id>` restores the `before` values for that run. Merges are not reversible, which is exactly why they need approval.

## Weekly digest (Slack)
One message per run:
```
🧹 CRM hygiene — week of Dec 14
Data quality score: 91.4% clean records (↑ 6.2 pts)
Auto-fixed: 214 (states 120 · titles 70 · names 14 · account links 10)
Merged after review: 3 duplicate pairs
Waiting for review: 61 tasks in HubSpot (duplicates 24 · loss reasons 18 · stale deals 12 · …)
Stale pipeline by rep: Derek Holloway 6 · Marcus Bell 4 · …
Still missing: 39 contact emails · 15 company industries
```

## Runs
- `python src/hygiene_bot.py` — scan, auto-fix, sync the review queue, execute approvals, post digest.
- `--dry-run` — print what it would do; no writes anywhere.
- `--no-slack`, `--undo <run_id>`.
- `.github/workflows/hygiene.yml` — weekly cron (Monday 08:00 UTC) plus a manual "Run workflow" button. Secrets: `HUBSPOT_TOKEN`, `SUPABASE_DB_URL`, `SLACK_WEBHOOK_URL` as GitHub repository secrets.
- `python src/validate_hygiene.py` — per category: answer-key items present in HubSpot, found, missed, false positives → recall and precision; confirms auto-fixes are visible in HubSpot and no task was created twice.

## Decisions (builder's calls, correct any)
- **Fix HubSpot only, log to Supabase.** HubSpot is the system being cleaned; Supabase base tables stay as the raw seed, so `python run_all.py` (or `load_hubspot.py`) restores the mess for a fresh demo. The audit tables show every change.
- **Rep and owner data comes from Supabase.** HubSpot deals and companies carry no owner (the reps aren't HubSpot users), so the bot joins on `supabase_id` to read each deal's rep and each account's owner. "Customer company with no owner" is therefore checked against `accounts.owner_id`.
- **Data-quality score** = share of HubSpot records (companies + contacts + deals) with no open finding. Shown with the change since the previous run.
- **Scoring scope:** an answer-key item counts only if its record is in HubSpot; a duplicate pair counts only if both contacts are. Any flag on a record not in the answer key is a false positive.
- **Reset story:** after merges, `load_hubspot.py` re-creates the merged-away contacts (upsert by `supabase_id`), so the demo is fully repeatable.
- **Reuse** `src/hubspot.py` (retries, rate limit) and the Week 2 normalization rules (one shared Python module, so intake and hygiene agree).
- **Slack channel:** reuse the existing webhook (`#lead-routing`) rather than asking for a second one; the README can note a real team would use `#revops`.
- **Success bar:** ≥ 95% recall on each auto-fix category, ≥ 90% recall and ≥ 95% precision on duplicates, 0 duplicate tasks, 0 merges without a completed task.
- **README:** a Week 3 section with the digest screenshot, a HubSpot task screenshot and the scorecard.

## Left to the builder
- Exact nickname list and state map (extend Week 2's).
- Task body wording, migration column details, digest emoji.
- How many example records the digest lists per "still missing" line.
