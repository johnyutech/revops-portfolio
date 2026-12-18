# CRM hygiene bot

[← Back to the README](../README.md)

**$3.6M of $9.7M open pipeline (38%) can't be trusted.** Those deals have had no activity for 30+ days or are past their close date. Each run, the bot finds this, fixes what is safe to fix, and puts everything else in front of a person.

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

![A [Hygiene] duplicate task in HubSpot with the reviewer's MERGE decision](hygiene_task.png)

The weekly digest. The first run (top) cleared the backlog; the run after the review (bottom) merged the 2 approved pairs:

![The CRM hygiene digest in Slack](hygiene_digest.png)

**How the stack fits:** lead routing cleans new leads at intake, and this bot cleans the backlog in HubSpot. **Gap:** its fixes stay in HubSpot. Nothing copies them back to the Supabase warehouse, so the dashboard still reads the original values.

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

**Production notes:** "today" is the data's as-of date (2026-11-30); production would use the real date. Tasks are unassigned because the reps aren't HubSpot users; production would assign each task to its rep. The digest reuses the lead-routing webhook (`#lead-routing`); a real team would post it to `#revops`.

## Run it
```bash
python src/hygiene_bot.py --dry-run --no-slack   # print the plan, write nothing
python src/hygiene_bot.py                        # fix, sync the review queue, post the digest
python src/validate_hygiene.py                   # the scorecard
python src/hygiene_bot.py --reset                # archive the bot's tasks and merged survivors, then: python src/load_hubspot.py
```
It is scheduled for Mondays at 08:00 UTC in [.github/workflows/hygiene.yml](../.github/workflows/hygiene.yml), and so far I have only started it by hand. Credentials come from the repository secrets `HUBSPOT_TOKEN`, `SUPABASE_DB_URL` and `SLACK_WEBHOOK_URL`, and no step prints them.
