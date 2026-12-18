> **Synthetic data.** Routelark is a fictional company and every customer, name and number here is simulated.

# Memo: where we lose revenue, and which renewals to work now

**To:** VP of Customer Success  |  **Data as of:** November 30, 2026

**Finding:** We lost $1.78M of ARR in 12 months, and gross retention fell from 97.4% to 91.8%. Large customers don't leave more often than others, but each one costs about $320k.

**At stake:** $7.69M renews in the next 120 days. I'd call $6.61M kept, with a range of $5.70M to $7.29M.

**Recommendation:** This week, call the six $250k+ customers who renew by January 2 ($2.20M). Five of them have no conversation on file. Start with Neal & Wallace ($388k, renews December 6).

## What we found

**1. Large accounts are where a save is worth most, not where we fail most.** Three customers were 54% of the loss. Customers that size were also 60% of our ARR.

| Customer size | Share of ARR | Share of losses | Customers lost | ARR lost in the group |
|---|---|---|---|---|
| $250k+ | 60% | 54% | 3 of 38 | 7.4% |
| $50k to $250k | 31% | 26% | 6 of 68 | 7.0% |
| Under $50k | 10% | 20% | 21 of 107 | 17.4% |

Had we kept those three, gross retention would be 96.2%. Net retention was 95.8%: SMB 88.1% ($217k lost), Mid-Market 92.8% ($660k), Enterprise 98.2% ($906k).

**2. Our warning comes late and misses some risk.** The health score turned red a median of 46 days before a customer left. Right now 15 accounts ($1.68M) show risk. Five of them ($994k) score healthy, and we only know because the customer told us.

## What to do this week

| Account | ARR | Renews | Owner | Next step |
|---|---|---|---|---|
| Neal & Wallace | $388k | Dec 6 | Ethan Cho | Nobody has asked. Find out who signs; 192 of 521 seats are idle |
| Summit | $327k | Dec 9 | Ethan Cho | Champion is leaving. Get a decision date and interim owner from the CFO, or offer a short extension |
| Jimenez | $338k | Mar 17 | Rachel Moreno | Techs lose work offline. The decision date they promised by Nov 22 isn't on file: ask for it |
| Lopez & Hodge | $329k | Feb 16 | Rachel Moreno | Spending freeze and 140 idle seats. Take the numbers to the CFO before he finds them |
| Tyler Medical | $261k | Feb 14 | Rachel Moreno | Champion leaves Dec 19. Get introduced to the CEO before then |

- **Work one list.** The [renewal list](RENEWALS.md) has all 25 accounts ($5.24M), with signer, open promises and due dates.
- **Share the load.** Of the 14 renewals of $250k+ ($4.82M) due in 120 days, nine are Rachel's. Please take some of those calls.
- **Take offline sync to Product.** Four at-risk accounts ($427k) raised it. Until Product commits, we shouldn't promise a date.
- **Keep small accounts low-touch.** They leave most often, but all 21 we lost came to $358k, about one large customer.
- **Log every outcome.** Keeping the four at-risk accounts of $250k+ protects $1.25M (4.9% of ARR), but no past save attempts are on record.

## Caveats

- **Part of the drop is how the data was made.** It allows no losses before March 2025, which could explain about 2 of the 6 points. Three large losses account for most of the rest.
- **Small numbers.** SMB customers do leave more often than Enterprise (p = 0.03), but segments next to each other can't be told apart. I chose the $250k line after seeing the losses.
- **We don't know why the three largest left.** None has a conversation on file. All three asked for offline photos; some customers who stayed did too, so it's a lead, not a cause.
- **The forecast leans on judgment.** I assume we keep 75% of the accounts that told us about a risk. Seat cuts aren't recorded, and past ARR is estimated from seat counts.

**Supporting work:** [loss by customer size](../../docs/retention/loss_by_size.png) · [retention by segment](../../docs/retention/nrr_by_segment.png) · [forecast backtest](12_forecast_backtest.sql) · [ten executive questions](EXEC_QUESTIONS.md)
