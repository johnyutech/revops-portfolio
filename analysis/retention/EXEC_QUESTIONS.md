# Ten questions a CRO or VP of CS would ask

> **Synthetic data.** Routelark is fictional. Trailing 12 months means December 1, 2025 to November 30, 2026.

Company totals for context: $1.78M of ARR churned, GRR 91.8%, NRR 95.8%. Definitions are at the top of each query. Re-run any of them with `python src/run_retention.py q01`.

**Three of these can't be answered well with this data (2, 5 and 6).** I say so in each, because a confident wrong answer is worse than none.

### 1. Which segment has the worst NRR, and is it churn or contraction?
**SMB, at 88.1%, and all of it is churn.** Mid-Market is 92.8% and Enterprise 98.2%. Contraction shows as zero everywhere because the data records no seat reductions.
**So what:** SMB lost only $217k, against $660k in Mid-Market and $906k in Enterprise. SMB is also only 6% of ARR, so its rate is the problem, not its dollars.
Query: [q01_worst_segment.sql](exec/q01_worst_segment.sql)

### 2. Do partner-sourced customers retain better than other sources?
**No evidence either way.** Partner NRR looks better (100.6% vs 94.0%), but partner customers left more often (7 of 37, or 19%, vs 14%). Lead source is confirmed by a won deal for only 12 of the 37, and 2 of those 12 left.
**So what:** partners earn their budget on win rate and speed (45% vs 27% in this data); don't add a retention claim yet.
Query: [q02_partner_retention.sql](exec/q02_partner_retention.sql)

### 3. How early does the health score flag customers that later churn?
**A median of 46 days before they leave, and it missed 2 of 50.** 38 of 50 got at least 30 days of warning, 1 got 60 and none got 90. The three $250k+ losses got 35 to 59 days. The usage drop it detects was built into the simulation, so this shows the score works as designed, not how well it would predict real customers.
**So what:** 46 days may be enough for a small account, but not to find a new sponsor at a large one, so large renewals need a calendar trigger.
Query: [q03_health_lead_time.sql](exec/q03_health_lead_time.sql)

### 4. How much ARR is at risk in the next two quarters, based on current health scores?
**$684k across 10 red accounts:** $273k renews by the end of February and $411k in March. Another $10.2M renews by May 31 and scores green.
**So what:** no red account renews after March 17. That reflects how short the score's view is, not proof that spring is safe.
Query: [q04_arr_at_risk.sql](exec/q04_arr_at_risk.sql)

### 5. Which CSM's book has the best and worst NRR, and is it explained by segment mix?
**Rachel Moreno's is best (98.2%) and Jasmine Patel's is lowest (88.1%), and segment explains it completely.** Each CSM owns one whole segment, so the two can't be separated.
**So what:** don't use this to judge people; comparing CSMs needs at least two in the same segment.
Query: [q05_csm_books.sql](exec/q05_csm_books.sql)

### 6. What usage behavior in the first 90 days best predicts expansion?
**None of the four we track.** Among 55 customers who reached a first renewal (20 expanded), seat use, logins per user and adoption of two features look the same in both groups. The largest gap, mobile app adoption, runs the wrong way and is within chance. The simulation assigns expansion at random, so this is the correct answer.
**So what:** don't enforce an onboarding milestone on this evidence; pick one with CSMs and test it on half of new customers.
Query: [q06_first_90_days.sql](exec/q06_first_90_days.sql)

### 7. Are we losing many small customers or a few big ones?
**By count, small ones. By dollars, a few big ones.** Three of the 30 lost customers were 54% of churned ARR. Had we kept them, GRR would be 96.2%. But customers that size were also 60% of ARR, so they left slightly less than their share: 7.4% of their ARR was lost, against 17.4% for customers under $50k.
**So what:** at this size, one large renewal moves company retention by more than a point, so plan those one account at a time. The reason is what each one costs, not how often they leave.
Queries: [q07_concentration.sql](exec/q07_concentration.sql), [10_loss_by_size.sql](10_loss_by_size.sql)

### 8. Does churn risk drop after the first renewal?
**No.** Customers left at 13% of first renewals, 18% of second and 13% of later ones. The differences are within chance.
**So what:** long-standing customers need renewal attention too; don't move all effort to new ones.
Query: [q08_risk_by_renewal_number.sql](exec/q08_risk_by_renewal_number.sql)

### 9. What is saving the at-risk accounts worth?
**$1.68M shows risk on the [renewal list](RENEWALS.md).** Keeping only its four $250k+ accounts protects $1.25M, or 4.9% of active ARR. Saving half of everything protects $839k (3.3%). These are scenarios, because the data has no history of save attempts.
**So what:** four accounts are worth more than saving half the list. For scale, 14 renewals of $250k+ ($4.82M) come up in the next 120 days, and we lost 3 of 38 that size last year.
Queries: [q09_value_of_saves.sql](exec/q09_value_of_saves.sql), [09_large_renewals.sql](09_large_renewals.sql)

### 10. Which healthy-looking renewals carry risk the health score can't see?
**Five accounts worth $994k:** Summit ($327k), Lopez & Hodge ($329k), Tyler Medical ($261k), Granite ($47k) and Stone ($30k). All score 85 or higher. The risks are champions leaving, budget freezes and a competitive evaluation.
**So what:** usage can't show that a sponsor is leaving, so every large renewal needs a person to ask.
Query: [q10_conversation_only_risk.sql](exec/q10_conversation_only_risk.sql)

## Checked against the answer key
- All 50 churned accounts, the 10 planted declining accounts and the 5 planted conversation-only risks match `ANSWER_KEY.md` exactly.
- The segment order (SMB worst, Enterprise best) matches churn odds set in the generator: 17%, 11% and 6% per renewal. The answer key doesn't list them.

## What looks unrealistic in the data
- **No contraction.** Real B2B SaaS customers cut seats and negotiate discounts at renewal.
- **Expansion is random** and only happens at renewal. Real expansion follows usage and can come mid-contract.
- **Churn depends only on segment.** Source, tier, onboarding and support history have no effect of their own.
- **The health score is too good.** Nearly every loss follows the same three-month decline.
- **No churn before March 6, 2025,** a rule in the generator, so early-2025 retention is overstated.
- **Older customers are survivors.** Anyone who left before December 2024 isn't in the data.
- **The CSM workload is uneven:** one CSM holds 57% of active ARR, and each segment has a single CSM.
