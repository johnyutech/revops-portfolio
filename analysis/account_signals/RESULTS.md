# Account signals: results

> **Synthetic data.** As of November 30, 2026. Written by `python src/account_signals.py`. Rules: [RULES.md](../../docs/account-signals/RULES.md), committed before the first run.

**21 of 250 active customers to call now ($2.48M ARR):** 15 for risk, 6 for expansion. 10 more to watch. 5 of the risk calls are accounts the health score doesn't show as red.

**237 of 250 accounts (95%) have no conversation in the last 45 days**, so for them only usage and support can fire. Missing calls are listed, not treated as safe.

| Verdict | Accounts | ARR |
|---|---|---|
| Call now: risk | 15 | $1.68M |
| Call now: expansion | 6 | $805k |
| Watch | 10 | $778k |
| No signal | 219 | $22.19M |

**New since Oct 31:** Allied Communications, Evergreen Fire & Safety, Tyler Medical Systems Service LLC, Kemp & Cunningham Mechanical, Summit Property Maintenance, Walker & Strong Line Contractors, Brock Network Services

## Who to call

Ranked: ARR per day until renewal, the renewal list's own order.

| # | Account | ARR | Renews | CSM | Verdict | Why |
|---|---|---|---|---|---|---|
| 1 | Summit Property Maintenance | $327k | Dec 9, 2026 | Ethan Cho | Call now: risk | 1 of 3 signal types, renews in 9 days. Customer told us (Nov 17, conv_c038): champion leaving. |
| 2 | Lopez & Hodge Plumbing & HVAC | $329k | Feb 16, 2027 | Rachel Moreno | Call now: risk | 1 of 3 signal types, renews in 78 days. Customer told us (Oct 24, conv_c028): budget freeze. |
| 3 | Tyler Medical Systems Service LLC | $261k | Feb 14, 2027 | Rachel Moreno | Call now: risk | 1 of 3 signal types, renews in 76 days. Customer told us (Nov 3, conv_c031): champion leaving. |
| 4 | Jimenez Mechanical | $338k | Mar 17, 2027 | Rachel Moreno | Call now: risk | 3 of 3 signal types, renews in 107 days. Usage (Nov 2026): active users down 53% vs a quarter earlier and 62% of seats idle. Support (90 days): CSAT 2.5. Customer told us (Nov 15, conv_c035): VP escalated a twice-reported, unresolved offline sync issue that has driven techs and dispatchers off the app, and tied the renewal to its fix. |
| 5 | Ironwood Alarm & Monitoring | $66k | Jan 12, 2027 | Ethan Cho | Call now: risk | 2 of 3 signal types, renews in 43 days. Usage (Nov 2026): active users down 54% vs a quarter earlier and 59% of seats idle. Support (90 days): CSAT 2.0. No conversation in 45 days. |
| 6 | Le & Garcia Facility Services LLC | $43k | Dec 31, 2026 | Jasmine Patel | Call now: risk | 1 of 3 signal types, renews in 31 days. Usage (Nov 2026): active users down 53% vs a quarter earlier and 71% of seats idle. No conversation in 45 days. |
| 7 | Allied Communications | $249k | Aug 17, 2027 | Rachel Moreno | Call now: expansion | No risk signal. 100% of seats in use (Nov 2026). No conversation in 45 days. |
| 8 | Coastal Facilities Group | $65k | Feb 6, 2027 | Ethan Cho | Call now: risk | 2 of 3 signal types, renews in 68 days. Usage (Nov 2026): active users down 56% vs a quarter earlier and 72% of seats idle. Support (90 days): 3 High/Urgent tickets. No conversation in 45 days. |
| 9 | Kemp & Cunningham Mechanical | $304k | Oct 17, 2027 | Rachel Moreno | Call now: expansion | No risk signal. Expansion talk (Nov 16, conv_c037). |
| 10 | Gonzalez Network Services Co. | $63k | Feb 5, 2027 | Jasmine Patel | Call now: risk | 2 of 3 signal types, renews in 67 days. Usage (Nov 2026): active users down 55% vs a quarter earlier and 61% of seats idle. Support (90 days): CSAT 2.0. No conversation in 45 days. |
| 11 | Evergreen Fire & Safety | $220k | Aug 30, 2027 | Rachel Moreno | Call now: expansion | No risk signal. Expansion talk (Nov 8, conv_c032). |
| 12 | Beck & Moss Energy Services | $73k | Mar 10, 2027 | Ethan Cho | Call now: risk | 1 of 3 signal types, renews in 100 days. Usage (Nov 2026): active users down 57% vs a quarter earlier and 73% of seats idle. No conversation in 45 days. |
| 13 | Miller Plumbing & HVAC | $10k | Dec 29, 2026 | Jasmine Patel | Call now: risk | 1 of 3 signal types, renews in 29 days. Usage (Nov 2026): active users down 50% vs a quarter earlier and 68% of seats idle. No conversation in 45 days. |
| 14 | Bluewater Alarm & Monitoring | $9k | Dec 7, 2026 | Jasmine Patel | Call now: expansion | No risk signal, renews in 7 days. 95% of seats in use (Nov 2026). No conversation in 45 days. |
| 15 | Granite Property Maintenance | $47k | May 17, 2027 | Ethan Cho | Call now: risk | 1 of 3 signal types. Customer told us (Oct 25, conv_c029): evaluating competitor. |
| 16 | Silverline Property Maintenance | $8k | Dec 27, 2026 | Jasmine Patel | Call now: risk | 2 of 3 signal types, renews in 27 days. Usage (Nov 2026): active users down 56% vs a quarter earlier and 67% of seats idle. Customer told us (Nov 11, conv_c033): Offline sync unresolved since June has eroded adoption, and the GM escalated with an undecided end-of-December renewal. |
| 17 | Stone Building Services Inc. | $30k | Mar 26, 2027 | Jasmine Patel | Call now: risk | 1 of 3 signal types, renews in 116 days. Customer told us (Oct 31, conv_c030): budget freeze. |
| 18 | Keystone Mechanical | $8k | Jan 16, 2027 | Jasmine Patel | Call now: risk | 2 of 3 signal types, renews in 47 days. Usage (Nov 2026): active users down 53% vs a quarter earlier and 71% of seats idle. Support (90 days): CSAT 2.0. No conversation in 45 days. |
| 19 | Frontier Communications | $10k | Feb 2, 2027 | Jasmine Patel | Call now: risk | 2 of 3 signal types, renews in 64 days. Usage (Nov 2026): active users down 57% vs a quarter earlier and 70% of seats idle. Customer told us (Nov 17, conv_c039): Long-requested reporting gap has collapsed adoption and the GM is undecided on the February renewal. |
| 20 | Walker & Strong Line Contractors | $12k | Feb 12, 2027 | Jasmine Patel | Call now: expansion | No risk signal, renews in 74 days. Expansion talk (Nov 24, conv_c040). |
| 21 | Brock Network Services | $12k | Mar 5, 2027 | Jasmine Patel | Call now: expansion | No risk signal, renews in 95 days. 96% of seats in use (Nov 2026). No conversation in 45 days. |

## Backtest: would it have warned us?

I scored every account at each of 15 month-ends, May 2025 to Jul 2026, using only what was known on that date. Then I checked who churned in the next 120 days. 46 churns fall in that window.

| Rule | Churns warned ahead | Median warning | Flagged account-months that churned within 120 days |
|---|---|---|---|
| **Call now: risk** | 44 of 46 | 56 days | 97 of 121 (80%) |
| Health score red alone | 42 of 46 | 46 days | 73 of 73 (100%) |
| Customer told us alone | 11 of 46 | 64 days | 16 of 16 (100%) |
| Any account, any month | | | 155 of 3270 (5%) |

- **What fired first** for the churns it warned about: usage 40, told us 10, support 8.
- **False alarms:** 24 flagged account-months didn't churn within 120 days. By what fired: support 24. Support tickets alone, near a renewal, are the noisy part of the rule. I haven't changed it, because the rules were fixed before the first run.
- **Churns warned by these rules but not by a red score:** 2 (Daniels Biomedical, Riverbend Property Maintenance).
- **Why the numbers look this good:** the simulation gives nearly every lost customer the same usage decline 60 to 90 days before it leaves, and the planted calls happen in the same window. This shows the rules and the backtest work, not that they would do this well on real customers.

## Checks against the planted answers

These can't fail on merit: the same plan made the data and these accounts. They check the plumbing.

- Risk only in a conversation, Call now: risk: **5 of 5**
- Angry customers whose problem was fixed, not Call now from the conversation: **3 of 3**
- Planted declining accounts (red today) with Usage firing: **10 of 10**
