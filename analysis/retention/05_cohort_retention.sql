-- Dollar retention by contract-start quarter at months 0, 3, 6, 9, 12, 18 and 24
--
-- gross = share of the cohort's first-contract ARR still there (expansion can't hide losses). net adds expansion.
-- Month m is each customer's own start date + m months, so mid-quarter starts line up.
-- Only customers old enough to have reached month m count, top and bottom; is_complete = false flags the rest.
--
-- How to read it
--   * Months 3-9 are 100% by contract: every contract is annual, so month 12 is the first chance to leave.
--   * No cohort has reached month 24 yet, so there is no month-24 row.
--   * Cohorts start in Dec 2024. Earlier customers are survivors and sit in v_retention_cohort_legacy.
select cohort, months, cohort_customers, customers_reached, is_complete, initial_arr, gross_retention, net_retention
from v_retention_cohort
order by cohort, months;
