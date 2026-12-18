# Revenue retention analysis

[← Back to the README](../README.md)

**Start with [the one-page memo](../analysis/retention/MEMO.md)**, written for a VP of Customer Success.

![Large customers don't leave more often; each one costs far more](retention/loss_by_size.png)

| Output | What it is |
|---|---|
| [MEMO.md](../analysis/retention/MEMO.md) | Finding, dollars, recommendation and caveats on one page |
| [RENEWALS.md](../analysis/retention/RENEWALS.md) | The 25 renewals that need a person, with signer, open promises, next step and due date, plus the 120-day forecast |
| [EXEC_QUESTIONS.md](../analysis/retention/EXEC_QUESTIONS.md) | Ten questions a CRO would ask, including the ones this data can't answer |
| [analysis/retention/](../analysis/retention/) | One SQL file per question, with the metric defined at the top |
| [Charts](retention/) | [Loss by size](retention/loss_by_size.png), [NRR by segment](retention/nrr_by_segment.png), [ARR waterfall](retention/arr_waterfall.png), [cohort heatmap](retention/cohort_heatmap.png) |

## What I changed my mind about
My first headline was that losses were concentrated in large accounts: three customers were 54% of the ARR lost. Then I compared that with their share of the base. Customers that size were 60% of ARR, so they left slightly *less* than their share. The advice to work large renewals first survived, for a different reason: each save is worth more.

## How it's built
- **ARR history:** the data holds only current ARR per account, so `0006_retention.sql` adds a view, `arr_movements`, that rebuilds opening, new, expansion and churned ARR from seat history and contract dates. The waterfall, GRR/NRR, cohorts and cuts sit on top of it. No stored data was added or changed.
- **Renewal list:** `0007_renewals.sql` adds `v_upcoming_renewals`. The memo, dashboard, Slack alert and forecast all read it. Signers, promises and next steps are my reading of each account's tickets and calls, kept in [renewal_plan.csv](../analysis/retention/renewal_plan.csv). In a real team they would be CRM fields.
- **Forecast:** each renewal is in one of three groups, each with its own keep rate. The [backtest](../analysis/retention/12_forecast_backtest.sql) shows where the rates come from, and the query says which ones are my judgment.
- **One definition of retention:** GRR (91.8%) and NRR (95.8%) use the same basis as the dashboard. Using signed deal amounts where they exist would give 95.5% NRR, because price changes at renewal don't show in seats; [07_nrr_basis_bridge.sql](../analysis/retention/07_nrr_basis_bridge.sql) explains the gap.

## Checks
`python src/validate_retention.py`: in all 9 quarters the waterfall adds up, starts where the last quarter ended and matches a separate rebuild from the raw tables. Ending ARR matches the accounts table for all 300 customers, and the numbers quoted in the memo match the database. The rebuild uses the same seat-based ARR estimate, so it catches arithmetic mistakes, not a wrong basis.

**Honest caveat:** this data has no contraction, assigns expansion at random and sets churn odds by segment only. [What looks unrealistic](../analysis/retention/EXEC_QUESTIONS.md#what-looks-unrealistic-in-the-data) lists every limit I found.

## Run it
```bash
python src/load_supabase.py            # applies all migrations, but also reloads the seed tables
                                       # (to add only the views, run 0006 and 0007 in the Supabase SQL editor)
python src/health_score.py             # needed after a reload: the renewal list reads the health score
python src/run_retention.py            # print every query's result (or: run_retention.py q07)
python src/renewals.py                 # rewrite RENEWALS.md from the data and the plan file
python src/build_retention_charts.py   # redraw docs/retention/*.png
python src/validate_retention.py       # reconcile everything; --live skips the demo-only checks
```
