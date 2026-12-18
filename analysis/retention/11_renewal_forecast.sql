-- How much of the ARR renewing in the next 120 days will we keep?
--
-- Each renewal falls in one group, and each group gets its own keep rate:
--   no known risk      what green accounts kept in five past windows: all of them pooled for the call (about 97%),
--                      the worst window for the low case and the best for the high case (12_forecast_backtest.sql)
--   customer told us   MY JUDGMENT, not data: 75% in the call, 0% in the low case, 100% in the high case
--   red score          0% in the low case and the call, because every account below green in the backtest was lost;
--                      50% in the high case, also my judgment
-- "size only" accounts count as no known risk. Only losing the customer is counted: seat cuts and discounts are not
-- in the data, so real renewals would come in lower.
with past_windows as (   -- share of ARR kept by accounts that were green at the start of each past window
    select r.snapshot, sum(r.arr) as arr_up, coalesce(sum(r.arr) filter (where r.lost), 0) as arr_lost
    from (
        select d.account_id, x.renewed_on, w.snapshot, d.churn_date is not distinct from x.renewed_on as lost,
               (select sum(m.arr_delta) from arr_movements m
                where m.account_id = d.account_id and m.movement_date < x.renewed_on) as arr
        from v_customer_dims d
        cross join v_retention_calendar k
        cross join lateral (select k.as_of - 120 * n as snapshot from generate_series(1, 5) n) w
        cross join lateral (select (d.contract_start + make_interval(years => y))::date as renewed_on
                            from generate_series(1, 10) y) x
        where x.renewed_on > w.snapshot and x.renewed_on <= w.snapshot + 120
          and (d.churn_date is null or x.renewed_on <= d.churn_date)
    ) r
    join lateral (select h.band from account_health h
                  where h.account_id = r.account_id and (h.month + interval '1 month')::date - 1 <= r.snapshot
                  order by h.month desc limit 1) h on h.band = 'green'
    group by r.snapshot
), past as (
    select 1 - sum(arr_lost) / sum(arr_up) as pooled, min(1 - arr_lost / arr_up) as worst, max(1 - arr_lost / arr_up) as best
    from past_windows
), groups as (
    select case why_listed when 'red score' then '3. Red score' when 'customer told us' then '2. Customer told us'
                else '1. No known risk' end as risk_group,
           count(*) as renewals, sum(arr) as arr_up
    from v_upcoming_renewals where days_left <= 120
    group by 1
), cases as (
    select g.*,
           arr_up * case left(risk_group, 1) when '1' then worst  when '2' then 0    else 0   end as low,
           arr_up * case left(risk_group, 1) when '1' then pooled when '2' then 0.75 else 0   end as call,
           arr_up * case left(risk_group, 1) when '1' then best   when '2' then 1    else 0.5 end as high
    from groups g cross join past
)
select coalesce(risk_group, 'Total') as risk_group, sum(renewals)::int as renewals, round(sum(arr_up)) as arr_up,
       round(sum(low)) as low_case, round(sum(call)) as my_call, round(sum(high)) as high_case,
       round(100 * sum(call) / sum(arr_up), 1) as pct_kept_in_call
from cases
group by rollup (risk_group)
order by risk_group;
