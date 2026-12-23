# Account signals

[← Back to the README](../README.md)

**One call list for every customer, not just the ones renewing soon.** Fixed rules combine three kinds of signal into
a verdict for each account: Call now for risk, Call now for expansion, Watch, or No signal. Each verdict comes with
the dated evidence behind it. The verdict, the call order and the reason go on the HubSpot company, and the Monday
renewal alert names the accounts that moved to Call now since last month.

**[Results](../analysis/account_signals/RESULTS.md)** · **[The rules, committed before the first run](account-signals/RULES.md)**

## What it found (as of Nov 30, 2026)

| | Accounts | ARR |
|---|---|---|
| Call now: risk | 15 | $1.68M |
| Call now: expansion | 6 | $805k |
| Watch | 10 | $778k |
| No signal | 219 | $22.19M |

- **The risk calls are the renewal list's 15 risk accounts.** On today's data the rules reach the same accounts. What
  they add: 6 expansion calls and 10 accounts to watch, none of them on the renewal list, and a verdict on every
  customer that people can sort by in HubSpot.
- **95% of customers have no conversation in the last 45 days.** For them only usage and support can fire, and the
  reason says the conversation is missing instead of treating silence as safe.

## Would it have warned us? A backtest

I scored every account at each month-end from May 2025 to July 2026, using only what was known on that date, and
checked who churned in the next 120 days.

| Rule | Churns warned ahead | Median warning | Flagged account-months that churned |
|---|---|---|---|
| **These rules: Call now for risk** | 44 of 46 | 56 days | 80% |
| Health score red alone | 42 of 46 | 46 days | 100% |
| All accounts, any month | | | 5% |

- **They warn about 10 days earlier than the health score and catch 2 more churns, at the cost of 24 false alarms.**
  Every false alarm was the support signal alone near a renewal. I kept the rule as written, because changing it
  after seeing the results would be tuning it to this data.
- **On this data the health score is already nearly perfect,** because the simulation gives nearly every lost customer
  the same usage decline. The backtest shows that the rules and the method work, not how they would do on real
  customers.

## How it works

| Signal type | Fires when |
|---|---|
| Usage | Active users down 20%+ vs a quarter earlier, or half the seats idle |
| Support | 2+ High/Urgent tickets in 90 days, or CSAT below 3 |
| Customer told us | The latest call in 45 days was read as medium/high risk, or names a champion leaving, a budget freeze or a competitor, at 0.6+ confidence |

- **Call now: risk** if the customer told us, two types fire, or one fires within 120 days of the renewal. **Watch** if
  one fires further out. **Call now: expansion** if no risk fires and the customer talked about growing, or 95%+ of
  seats are in use.
- **A renewal date alone never puts an account on the list.** It only makes an existing signal more urgent.
- **No confidence score.** The reason says how many of the three types fired ("2 of 3"), because a number like 0.8
  would suggest a calibration this data can't support.
- Usage and the health score count as one type, so a usage drop isn't counted twice.
- **Order:** Call now first, then Watch; within each, ARR per day until renewal, the renewal list's own order.

**In HubSpot**, three company properties in their own "Account signals" group: `rl_signal_verdict` (a picklist),
`rl_signal_rank` (a number to sort by) and `rl_signal_reason` (the dated evidence). They use the conversation write-back's
safeguards: a value a person has edited is never overwritten, every write is logged with its before and after value,
and a second run changes nothing. HubSpot writes run from my machine, not the public weekly job.

## What to know before you trust it

- **I wrote the thresholds,** and I knew which accounts were planted when I did. To limit that, the
  [rules](account-signals/RULES.md) were committed before the first run, and no rule has changed since.
- **The planted checks can't fail on merit** (5 of 5 hidden-risk accounts, 3 of 3 angry-but-fixed customers left
  alone, 10 of 10 declining accounts). They check the plumbing, not the judgment.
- **The "customer told us" signal relies on AI readings that no person has checked yet.** The 20 blind labels in
  [conversation intelligence](conversation-intelligence.md) are still to do.
- **Expansion is thin.** Seat counts in this data only go up, and only a few accounts are near full.

## Run it

```bash
python src/account_signals.py                       # analysis/account_signals/RESULTS.md, incl. the backtest
python src/account_signals.py --hubspot --dry-run   # print the HubSpot plan
python src/account_signals.py --hubspot             # write the three company properties
python src/renewal_alert.py --dry-run               # the Monday alert, with the "moved to Call now" line
python -m pytest tests/test_account_signals.py
```
