-- Is retention getting worse? This year against the year before, same method.
--
-- Cohort = customers under contract when the year starts; churn = their ARR lost during it.
-- Read with care: the simulation allows no churn before March 6, 2025, so the earlier year is flattered.
-- Its first three months of renewals had no losses by construction. first_quarter_renewal_arr shows how much that was.
with years as (
    select y.label, y.from_day, y.from_day + interval '1 year' as to_day
    from v_retention_calendar k
    cross join lateral (values ('Dec 2024 - Nov 2025', k.window_start), ('Dec 2025 - Nov 2026', k.ttm_start)) y(label, from_day)
), by_account as (
    select y.label, y.from_day, m.account_id,
           sum(m.arr_delta) filter (where m.movement_date < y.from_day)                             as start_arr,
           coalesce(sum(m.arr_delta) filter (where m.movement_type = 'churn' and m.movement_date >= y.from_day
                                             and m.movement_date < y.to_day), 0)                    as churn_arr
    from years y cross join arr_movements m
    group by y.label, y.from_day, m.account_id
)
select b.label, count(*) as customers, count(*) filter (where churn_arr < 0) as lost, round(sum(start_arr)) as start_arr,
       -- a churned customer takes any expansion with it; GRR counts only the ARR it started with
       round(sum(least(start_arr, -churn_arr)) filter (where churn_arr < 0)) as start_arr_lost,
       round(100 * (1 - coalesce(sum(least(start_arr, -churn_arr)) filter (where churn_arr < 0), 0) / sum(start_arr)), 1) as grr_pct,
       (select round(sum(d.arr)) from v_customer_dims d
        where extract(month from d.contract_start) in (12, 1, 2) and d.contract_start < b.from_day
          and (d.churn_date is null or d.churn_date >= b.from_day)) as first_quarter_renewal_arr
from by_account b
where round(start_arr, 2) > 0
group by b.label, b.from_day
order by b.from_day;
