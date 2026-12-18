-- Q1. Which segment has the worst NRR, and is it churn or contraction?
-- The last columns split the gap below 100% into its parts, in points of starting ARR.
select value as segment, start_customers, churned_customers, start_arr, -churn_arr as churned_arr, grr, nrr,
       round(100 * expansion_arr / start_arr, 1)   as expansion_pts,
       round(100 * contraction_arr / start_arr, 1) as contraction_pts,
       round(100 * churn_arr / start_arr, 1)       as churn_pts,
       round(churn_arr / sum(churn_arr) over (), 3) as share_of_churned_arr
from v_retention_ttm
where dimension = 'Segment'
order by nrr;
