-- Do large accounts leave more often, or does each one just cost more?
--
-- Compares each size band's share of ARR lost with its share of ARR at the start. If the two match, the band is not
-- a retention problem, only a place where one loss is expensive.
-- Trailing 12 months. Size = ARR on Dec 1, 2025. The bands were chosen after seeing the losses.
with sized as (
    select *, case when start_arr >= 250000 then '1. $250k+' when start_arr >= 50000 then '2. $50k-$250k'
                   else '3. Under $50k' end as size_band
    from v_retention_ttm_account
    where start_arr > 0
)
select size_band, count(*) as customers, count(*) filter (where churn_arr < 0) as lost,
       round(sum(start_arr)) as start_arr, round(-sum(churn_arr)) as arr_lost,
       round(100 * sum(start_arr) / sum(sum(start_arr)) over (), 1) as pct_of_start_arr,
       round(100 * sum(churn_arr) / sum(sum(churn_arr)) over (), 1) as pct_of_arr_lost,
       round(-100 * sum(churn_arr) / sum(start_arr), 1)             as pct_of_band_arr_lost
from sized
group by size_band
order by size_band;
