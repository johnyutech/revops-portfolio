-- Gross and net revenue retention, trailing 12 months (Dec 1, 2025 to Nov 30, 2026)
--
-- Cohort = customers under contract at the start of the window. Customers signed later are excluded throughout.
-- GRR = (starting ARR - contraction - churn) / starting ARR.              Can't exceed 100%.
-- NRR = (starting ARR + expansion - contraction - churn) / starting ARR.  = the cohort's ARR now / its ARR then.
--
-- Assumptions
--   * Changes count on the day they take effect. No proration: a mid-month churn removes the full ARR that day.
--   * Starting ARR is rebuilt from seats (current ARR x seats then / seats now); see migration 0006.
--   * Contraction is 0 because the data holds no seat reductions. GRR here is churn only.
select start_customers, start_arr, expansion_arr, contraction_arr, churn_arr, end_arr, grr, nrr
from v_retention_ttm
where dimension = 'All';
