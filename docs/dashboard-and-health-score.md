# Pipeline dashboard and customer health score

[← Back to the README](../README.md)

**25 renewals worth $5.24M need a person now, and 15 of them ($1.68M) show risk.** The dashboard opens on that number, then gives the CSMs one list, most urgent first: ARR, days left, why the account is listed, health, seats in use, last conversation, CSM, next step and due date. The Slack alert and [the renewal document](../analysis/retention/RENEWALS.md) use the same list.

**[Open the live dashboard](https://johnyutech.github.io/revops-portfolio/dashboard/)**: one page, a segment filter that scopes every number (and is kept in the link), hover tooltips, a table view under each chart, and light and dark mode.

![Tiles, this week's summary and the renewal call list](dashboard_health.png)

![Pipeline by close month split into healthy and needs-cleanup, and reps vs the rest of their segment](dashboard_pipeline.png)

**What's on the page** (as of Nov 30, 2026):

| Question | Answer |
|---|---|
| Which renewals need a call? | 25 accounts, $5.24M: 10 with a red score ($684k), 5 that told us about a risk ($994k) and 10 listed for size. 2 more are on a yellow watch list |
| Are we keeping revenue? | Gross revenue retention 91.8% over 12 months (30 of 213 accounts churned, 14.1% logo churn). Of the ARR up for renewal, 97.4% was kept across 2025 and 90.5% in Q3 2026. That gap comes from a few large losses, not a proven trend (see [Revenue retention analysis](retention-analysis.md)) |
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

**How it's built:** `supabase/migrations/0004_analytics.sql` adds two views, `v_deal_facts` (one row per deal with rep, cycle days and close quarter) and `v_account_health` (latest score per active account with ARR, renewal, AE and CSM), and the `account_health` table. `0007_renewals.sql` adds `v_upcoming_renewals`, the one source for the renewal list and forecast; `src/renewals.py` joins it to the hand-written plan. `src/gtm_metrics.py` holds the retention, renewal and pipeline definitions, with unit tests. `src/build_dashboard.py` writes one self-contained HTML page with plain SVG, no chart library and no external requests. Every account in the data is fictional.

**Tableau version:** `python src/export_tableau.py` writes the same data to CSVs in [tableau/](../tableau/), and [tableau/BUILD_GUIDE.md](../tableau/BUILD_GUIDE.md) gives the calculated fields, sheet-by-sheet build and a table of numbers the workbook must match.

**The weekly job:** [weekly_refresh.yml](../.github/workflows/weekly_refresh.yml) is scheduled for Mondays at 08:30 UTC, after the hygiene bot. So far I have only started it by hand. It rescores every account, rebuilds the page, checks it, publishes it if it changed, then posts the renewal list to Slack.

- **What can stop it:** the checks run with `--live`. They ask whether the page matches the data, whether the ARR reconciles and whether any large or red renewal is missing from the list. They don't compare with the planted answers, so a real new loss gets published. I tested this by marking a $388k customer as lost inside a database transaction that I rolled back: the live checks passed, and the demo-only checks failed as they should.
- **When it stops:** Slack gets a message with a link to the run, and nothing is published.
- **Limit:** the dataset is a frozen snapshot with a fixed "today", so the numbers stay the same each week. Live use would need a daily data load and the real date.

**Honest caveat:** this dataset plants a 3-month usage decline before every churn, and the score measures exactly that decline. So the backtest shows the score recovers the planted signal, not how it would do on real customers: 83 of 83 red account-months with 3 months of follow-up churned within 3 months, which real data would never give. The thresholds were also chosen after comparing the 10 sliding accounts with the rest of the base. In production the weights would be tuned on real churn history, held out by time, and the score refreshed every week after the usage sync.

## Run it
```bash
python src/health_score.py      # score every account-month into account_health
python src/validate_week4.py    # check the views and the score against ANSWER_KEY.md
python src/build_dashboard.py   # write docs/dashboard/index.html (skipped when nothing but the date would change)
python src/renewal_alert.py --dry-run   # print the Slack renewal alert without posting it
```
