> **Synthetic data.** Routelark is a fictional company and every customer, name and number here is simulated.

# Memo: where we lose revenue, and which renewals to work now

**To:** VP of Customer Success  |  **Data as of:** November 30, 2026

**Finding:** We lost $1.78M of ARR in 12 months, and three customers were 54% of it.

**At stake:** Another $1.68M across 15 named accounts shows risk now and renews by mid-May.

**Recommendation:** Keep CSM coverage where it is. Start every $250k+ renewal 120 days out with an executive sponsor check, beginning with Summit ($327k, renews December 9).

## What we found

**1. The losses are concentrated.** Gross retention was 91.8% and net retention 95.8%. Had we kept the three largest customers we lost, gross retention would have been 96.2%. We lost 3 of 38 renewals worth $250k or more.

**2. The segment with the worst rate is not where most of the money went.** SMB customers leave most often, but Mid-Market and Enterprise were 88% of the dollars lost.

| Segment | Net retention | Customers lost | ARR lost |
|---|---|---|---|
| SMB | 88.1% | 17 of 79 | $217k |
| Mid-Market | 92.8% | 9 of 79 | $660k |
| Enterprise | 98.2% | 4 of 55 | $906k |

**3. Our warning comes late and misses some risk.** The health score turned red a median of 46 days before a customer left, and 35 to 59 days before the three largest losses. Five of the 15 accounts ($994k) still score healthy. We only know about them because the customer told us.

## What to do

| Account | ARR | Renews | Owner | Next step |
|---|---|---|---|---|
| Summit | $327k | Dec 9 | Ethan Cho | Champion is leaving. Agree an interim owner with their finance lead and CEO before the 9th |
| Tyler Medical | $261k | Feb 14 | Rachel Moreno | Champion leaves Dec 19. Meet the CEO before then |
| Lopez & Hodge | $328k | Feb 16 | Rachel Moreno | Spending freeze. Take an ROI case to the CFO in December |
| Jimenez | $338k | Mar 17 | Rachel Moreno | Techs lose work offline. Bring a Product lead and a dated plan |

- **Make it a routine.** 14 renewals of $250k+ ($4.82M) fall in the next 120 days: nine are Rachel's and five are Ethan's. Please take some of Rachel's sponsor calls.
- **Work the other 11 from the [action list](ACTION_LIST.md),** each with an owner and date. Review it weekly, and escalate any account with no customer contact in 7 days.
- **Take offline sync to Product.** Four of the 15 accounts ($427k) raised it. "It's a one-item list. Fix the offline syncing," one told us.

## What it could be worth

Keeping the four accounts above protects $1.25M, or 4.9% of today's ARR. Saving half of the full $1.68M protects $839k (3.3%). These are scenarios, not forecasts, because we have no record of past save attempts. Log every outcome from now on.

## Caveats

- **Small numbers.** Three losses drive the headline, and the segment rates overlap statistically. The $250k line was chosen after seeing the losses.
- **We don't know why the biggest customers left.** None of the three largest has a conversation on file.
- **The data is generous.** Usage drops before every loss by design, so real warnings would be weaker. Seat cuts aren't recorded, and past ARR is estimated from seat counts.
- **No onboarding milestone is proposed.** Nothing in the first 90 days of usage predicted expansion.

**Supporting work:** [cohort heatmap](../../docs/retention/cohort_heatmap.png) · [retention by segment](../../docs/retention/nrr_by_segment.png) · [largest losses](exec/q07_concentration.sql) · [warning time](exec/q03_health_lead_time.sql) · [large renewals](09_large_renewals.sql) · [ten executive questions](EXEC_QUESTIONS.md)
