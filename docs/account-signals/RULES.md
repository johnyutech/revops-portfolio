# Account signals: rules, written before the first run

[← Account signals](../account-signals.md)

I wrote this file and committed it before running the rules on any data, so the rules couldn't be tuned to find the
planted accounts afterwards. If a rule changes later, the change goes at the bottom with the numbers before and after.

**What I already knew when I wrote it:** I built the data, so I know which accounts were planted (ANSWER_KEY.md). The
thresholds below reuse numbers already in the project where one exists, and I say where each number comes from.

## Inputs, all as of a date D

D is a month-end. Nothing dated after D is used, so the same rules can score any past month for the backtest.

- **Usage:** the `account_health` row for D's month (active users, seats, trend). No new usage logic.
- **Support:** the same row's 90-day ticket counts and CSAT.
- **Conversations:** the latest support or CSM conversation on or before D, only if it is within 45 days of D
  (`TASK_WINDOW_DAYS`, the window the write-back already uses for next steps).

## Three signal types

Usage and the health score are one type, so a usage drop is never counted twice.

| Type | Fires when | Where the number comes from |
|---|---|---|
| **Usage** | Active users are down 20% or more vs a quarter earlier, **or** half the seats or more are idle | 20% is `USAGE_DROP` in the write-back. Half idle is my choice |
| **Support** | 2+ High or Urgent tickets in 90 days, **or** average CSAT below 3 | My choice. Two High tickets cost 8 of the score's 20 support points |
| **Customer told us** | The conversation was read as medium or high churn risk, **or** it names a champion leaving, a budget freeze or a competitor under evaluation, **and** the reading's confidence is 0.6 or more | 0.6 is `MIN_CONFIDENCE`, the write-back's existing gate |

**Expansion** is kept apart from risk: the conversation was read as expansion talk, or 95% or more of seats are active.

## Verdict

| Verdict | When |
|---|---|
| **Call now: risk** | The customer told us, **or** two or more types fire, **or** one type fires and the renewal is within 120 days |
| **Call now: expansion** | No risk type fires, and expansion does |
| **Watch** | One risk type fires and the renewal is more than 120 days away |
| **No signal** | Nothing fires |

- **A renewal date alone never puts an account on the list.** It only raises one signal from Watch to Call now.
- **No numeric confidence.** Each verdict says how many of the three types fired, for example "2 of 3".
- **Missing calls are shown, not treated as safe.** About 90% of accounts have no recent conversation, so the reason
  says "no conversation in 45 days" instead of implying the customer is happy.
- **Rank:** Call now first, then Watch. Within each, ARR divided by days to renewal (at least 30), the renewal list's
  own ordering. No signal gets no rank.
- **New since last month:** Call now at D, but not at the month-end before.

## What I expect before running it

- The 5 accounts whose risk only shows in a conversation (acc_0127, acc_0140, acc_0248, acc_0298, acc_0404) come out
  **Call now: risk**. This is a plumbing check: the same plan made the data and the rule, so it can't fail on merit.
- The 10 planted declining accounts fire Usage. Those renewing within 120 days come out Call now, the rest Watch.
- The 3 angry-but-fixed customers (conv_c004, c032, c037) are **not** Call now from the conversation alone, because
  their calls were read as low risk.
- **The real test is the backtest.** Score every month-end from the first month a trend exists to August 31, 2026 for
  every account active on that date, and see which accounts churned in the next 120 days. Report:
  - how many of the churned accounts were Call now beforehand, and how far ahead;
  - the share of Call now account-months that churned, against the share for all account-months;
  - the same two numbers for "health score red" alone, to see whether this adds anything to the score.

  The usage part will look good because the simulation gives nearly every lost customer the same decline. I'll say so
  next to the result.

## Changes after the first run

- **The backtest ends at July 31, 2026, not August 31.** August 31 plus 120 days runs past the data's end date
  (November 30), so August's outcomes aren't complete. A correction, not a change to any rule.
- **No rule has changed.** The first run found that every one of the 24 false alarms in the backtest was the Support
  signal alone near a renewal. I left the rule as written and report it in the results instead of tuning it away.
