-- Q7. Are we losing many small customers or a few big ones?
-- Churned customers ranked by ARR, with the running share of churned ARR and the GRR we'd have without the losses so far.
with base as (select sum(start_arr) as start_arr from v_retention_ttm_account),
lost as (
    select t.account_id, t.account_name, t.segment, t.churn_date, -t.churn_arr as arr,
           row_number() over (order by t.churn_arr) as rank,
           sum(-t.churn_arr) over (order by t.churn_arr, t.account_id) as running,
           sum(-t.churn_arr) over ()                as total
    from v_retention_ttm_account t where t.churn_arr < 0
)
select rank, account_name, segment, churn_date, arr, round(running / total, 3) as running_share,
       round(1 - (total - running) / start_arr, 4) as grr_had_we_kept_these
from lost cross join base
order by rank;
