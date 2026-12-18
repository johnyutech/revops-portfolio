-- ARR waterfall by quarter: starting ARR + new + expansion + contraction + churn = ending ARR
--
-- new = first contracts; expansion = seats added at a renewal; contraction and churn are negative.
-- Partial quarters are flagged as in 02. Expansion includes any price change at the same renewal.
-- check_diff recomputes the end from the rounded parts (cents only). The stronger tests, against the accounts
-- table and the dashboard, are in src/validate_retention.py.
select quarter, is_partial, start_arr, new_arr, expansion_arr, contraction_arr, churn_arr, end_arr,
       start_arr + new_arr + expansion_arr + contraction_arr + churn_arr - end_arr as check_diff,
       new_customers, churned_customers
from v_arr_waterfall_quarterly
order by quarter_start;
