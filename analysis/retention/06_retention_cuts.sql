-- Trailing-12-month retention by segment, pricing tier, lead source and CSM
--
-- Same definitions as 01. Each dimension adds up to the company total.
-- Limits to respect when reading this
--   * CSM is the same cut as segment: there is one CSM per segment.
--   * Lead source comes from the won deal for 55 of these 213 customers; for the rest it is inferred from the
--     earliest contact (6 have none recorded and show as Unknown).
--   * Groups with few churned customers move a lot on one account. Check churned_customers first.
select dimension, value, start_customers, churned_customers, start_arr, expansion_arr, contraction_arr, churn_arr,
       grr, nrr, logo_retention
from v_retention_ttm
where dimension <> 'All'
order by dimension, nrr;
