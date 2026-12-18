-- Revenue retention: ARR movements rebuilt from existing tables, and the views dashboards read.
-- Views only: no stored data is added or changed. Idempotent: dropped and recreated in dependency order.
--
-- THE ARR BASIS (same as src/gtm_metrics.py, so GRR/NRR match the published dashboard):
--   accounts.arr is CURRENT ARR (frozen at churn). Earlier ARR = arr x seats then / seats in the last usage month.
-- What that means:
--   * Price changes at renewal can't be seen: the whole difference lands in seats (see 07_nrr_basis_bridge.sql).
--   * No account ever reduces seats in this data, so contraction is 0. That is a data gap, not a finding.
--   * A seat change is dated to the contract anniversary it belongs to, not the later month it first shows up in usage.
-- These views read base tables only. 0005 drops its views without CASCADE, so depending on one would break reloads.
-- security_invoker keeps the tables' row-level security in force for the API roles.

drop view if exists v_retention_cohort_legacy, v_retention_cohort, v_retention_ttm, v_retention_ttm_account,
    v_retention_quarterly, v_arr_waterfall_quarterly, v_arr_account_quarter, arr_movements,
    v_customer_dims, v_retention_calendar;

-- The snapshot date and windows, derived from the data: the last day of the latest usage month.
create view v_retention_calendar with (security_invoker = true) as
select min(month)                                             as window_start,      -- 2024-12-01
       (max(month) + interval '1 month')::date - 1            as as_of,             -- 2026-11-30
       (max(month) - interval '11 months')::date              as ttm_start          -- 2025-12-01
from product_usage_monthly;

-- One row per customer (active or churned) with the fields we cut retention by.
-- Lead source: the won deal's source when there is one (122 customers); otherwise the earliest contact's
-- lead source, which is an inference (source_basis = 'first contact').
create view v_customer_dims with (security_invoker = true) as
select a.id as account_id, a.name as account_name, a.segment, a.tier, a.status, a.arr,
       a.contract_start, a.renewal_date, a.churn_date, csm.full_name as csm,
       coalesce(d.source, c.lead_source, 'Unknown')                 as lead_source,
       case when d.source is not null then 'won deal' when c.lead_source is not null then 'first contact'
            else 'unknown' end                                      as source_basis,
       d.amount                                                     as signed_arr
from accounts a
left join team_members csm on csm.id = a.csm_id
left join lateral (select o.source, o.amount from opportunities o
                   where o.account_id = a.id and o.is_won order by o.close_date, o.id limit 1) d on true
left join lateral (select k.lead_source from contacts k
                   where k.account_id = a.id order by k.created_at, k.id limit 1) c on true
where a.status in ('active', 'churned');

-- One row per change in an account's ARR. Summing arr_delta up to any date gives ARR at the close of that day.
--   opening      ARR already under contract when the data starts (dated the day before the window)
--   new          first contract, on contract_start
--   expansion / contraction   seat change at a renewal, on the contract anniversary
--   churn        contract not renewed, on churn_date (removes all remaining ARR)
-- basis: 'recorded' = seats never changed, so this is the ARR on the account; 'estimated' = rebuilt from seats.
create view arr_movements with (security_invoker = true) as
with seats as (
    select u.account_id, u.month, u.seats_purchased as seats,
           lag(u.seats_purchased) over w                                                        as prev_seats,
           first_value(u.seats_purchased) over w                                                as first_seats,
           last_value(u.seats_purchased) over (w rows between unbounded preceding and unbounded following) as last_seats
    from product_usage_monthly u
    window w as (partition by u.account_id order by u.month)
), arr_by_month as (
    select s.account_id, s.month, s.prev_seats, s.first_seats <> s.last_seats as changed,
           d.arr * s.seats / s.last_seats                  as arr,
           d.arr * (s.seats - s.prev_seats) / s.last_seats as step,
           d.contract_start, d.churn_date
    from seats s
    join v_customer_dims d using (account_id)
)
select m.account_id,
       case when m.contract_start < k.window_start then k.window_start - 1 else m.contract_start end as movement_date,
       case when m.contract_start < k.window_start then 'opening' else 'new' end                     as movement_type,
       m.arr                                                                                          as arr_delta,
       case when m.changed then 'estimated' else 'recorded' end                                       as basis
from arr_by_month m cross join v_retention_calendar k
where m.prev_seats is null
union all
select account_id,
       (contract_start + make_interval(years => extract(year from age(month, contract_start))::int))::date,
       case when step > 0 then 'expansion' else 'contraction' end,
       step, 'estimated'
from arr_by_month
where step <> 0
union all
select account_id, churn_date, 'churn', -arr, 'recorded'
from v_customer_dims
where churn_date is not null;

-- ARR bridge per account per calendar quarter: start + new + expansion + contraction + churn = end.
-- The data covers Dec 2024 to Nov 2026, so 2024-Q4 and 2026-Q4 are partial.
-- start_arr and end_arr are rounded to cents so a churned account is exactly 0: seat ratios leave tiny residues
-- that would otherwise pass "start_arr > 0" and count the account as a customer.
create view v_arr_account_quarter with (security_invoker = true) as
with quarters as (
    select q::date as quarter_start, (q + interval '3 months')::date - 1 as quarter_end, k.window_start, k.as_of
    from v_retention_calendar k,
         generate_series(date_trunc('quarter', k.window_start), k.as_of, interval '3 months') q
)
select to_char(q.quarter_start, 'YYYY-"Q"Q')                          as quarter,
       q.quarter_start,
       (q.quarter_start < q.window_start or q.quarter_end > q.as_of)  as is_partial,
       m.account_id,
       round(coalesce(sum(m.arr_delta) filter (where m.movement_date < greatest(q.quarter_start, q.window_start)), 0), 2) as start_arr,
       coalesce(sum(m.arr_delta) filter (where x.in_q and m.movement_type = 'new'), 0)         as new_arr,
       coalesce(sum(m.arr_delta) filter (where x.in_q and m.movement_type = 'expansion'), 0)   as expansion_arr,
       coalesce(sum(m.arr_delta) filter (where x.in_q and m.movement_type = 'contraction'), 0) as contraction_arr,
       coalesce(sum(m.arr_delta) filter (where x.in_q and m.movement_type = 'churn'), 0)       as churn_arr,
       round(sum(m.arr_delta), 2)                                                              as end_arr
from quarters q
join arr_movements m on m.movement_date <= q.quarter_end
cross join lateral (select m.movement_date >= greatest(q.quarter_start, q.window_start) as in_q) x
group by q.quarter_start, q.quarter_end, q.window_start, q.as_of, m.account_id;

create view v_arr_waterfall_quarterly with (security_invoker = true) as
select quarter, quarter_start, is_partial,
       round(sum(start_arr), 2)       as start_arr,
       round(sum(new_arr), 2)         as new_arr,
       round(sum(expansion_arr), 2)   as expansion_arr,
       round(sum(contraction_arr), 2) as contraction_arr,
       round(sum(churn_arr), 2)       as churn_arr,
       round(sum(end_arr), 2)         as end_arr,
       count(*) filter (where new_arr > 0)   as new_customers,
       count(*) filter (where churn_arr < 0) as churned_customers
from v_arr_account_quarter
group by quarter, quarter_start, is_partial;

-- Quarterly retention on STARTING ARR (all customers, whether or not they were up for renewal), not annualized.
-- This is not the dashboard's "renewal GRR", which divides by the ARR that came up for renewal in the quarter.
create view v_retention_quarterly with (security_invoker = true) as
select quarter, quarter_start, is_partial,
       count(*)                                                                             as start_customers,
       count(*) filter (where churn_arr < 0)                                                as churned_customers,
       round(sum(start_arr), 2)                                                             as start_arr,
       round(1 + sum(contraction_arr + churn_arr) / sum(start_arr), 4)                      as grr,
       round(1 + sum(expansion_arr + contraction_arr + churn_arr) / sum(start_arr), 4)      as nrr,
       round(1 - count(*) filter (where churn_arr < 0)::numeric / count(*), 4)              as logo_retention
from v_arr_account_quarter
where start_arr > 0
group by quarter, quarter_start, is_partial;

-- Trailing 12 months, one row per customer under contract at the start of the window.
create view v_retention_ttm_account with (security_invoker = true) as
select d.account_id, d.account_name, d.segment, d.tier, d.lead_source, d.source_basis, d.csm, d.churn_date,
       round(sum(m.arr_delta) filter (where m.movement_date < k.ttm_start), 2)                             as start_arr,
       coalesce(sum(m.arr_delta) filter (where m.movement_date >= k.ttm_start and m.movement_type = 'expansion'), 0)   as expansion_arr,
       coalesce(sum(m.arr_delta) filter (where m.movement_date >= k.ttm_start and m.movement_type = 'contraction'), 0) as contraction_arr,
       coalesce(sum(m.arr_delta) filter (where m.movement_date >= k.ttm_start and m.movement_type = 'churn'), 0)       as churn_arr,
       round(sum(m.arr_delta), 2)                                                                          as end_arr
from arr_movements m
join v_customer_dims d using (account_id)
cross join v_retention_calendar k
group by d.account_id, d.account_name, d.segment, d.tier, d.lead_source, d.source_basis, d.csm, d.churn_date
having round(sum(m.arr_delta) filter (where m.movement_date < k.ttm_start), 2) > 0;

-- The same window summarized for every cut we report. dimension = 'All' is the company total.
create view v_retention_ttm with (security_invoker = true) as
select c.dimension, c.value,
       count(*)                                                                        as start_customers,
       count(*) filter (where t.churn_arr < 0)                                         as churned_customers,
       round(sum(t.start_arr), 2)                                                      as start_arr,
       round(sum(t.expansion_arr), 2)                                                  as expansion_arr,
       round(sum(t.contraction_arr), 2)                                                as contraction_arr,
       round(sum(t.churn_arr), 2)                                                      as churn_arr,
       round(sum(t.end_arr), 2)                                                        as end_arr,
       round(1 + sum(t.contraction_arr + t.churn_arr) / sum(t.start_arr), 4)           as grr,
       round(sum(t.end_arr) / sum(t.start_arr), 4)                                     as nrr,
       round(1 - count(*) filter (where t.churn_arr < 0)::numeric / count(*), 4)       as logo_retention
from v_retention_ttm_account t
cross join lateral (values ('All', 'All'), ('Segment', t.segment), ('Tier', t.tier),
                           ('Lead source', t.lead_source), ('CSM', t.csm)) c (dimension, value)
group by c.dimension, c.value;

-- Cohorts by contract-start quarter, for customers whose whole history is in the data.
-- gross = share of first-contract ARR still there (expansion can't offset losses); net includes expansion.
-- Only customers old enough to have reached month m count, in both the numerator and the denominator;
-- is_complete is false when part of the cohort hasn't got there yet. No row = nobody has.
create view v_retention_cohort with (security_invoker = true) as
with base as (
    select m.account_id, m.movement_date as start_date, m.arr_delta as initial_arr,
           to_char(m.movement_date, 'YYYY-"Q"Q') as cohort
    from arr_movements m where m.movement_type = 'new'
), points as (
    select b.*, n.months, (b.start_date + make_interval(months => n.months))::date as at_date
    from base b cross join (values (0), (3), (6), (9), (12), (18), (24)) n (months)
), arr_at as (
    select p.cohort, p.months, p.account_id, p.initial_arr, sum(m.arr_delta) as arr
    from points p
    join v_retention_calendar k on p.at_date <= k.as_of
    join arr_movements m on m.account_id = p.account_id and m.movement_date <= p.at_date
    group by p.cohort, p.months, p.account_id, p.initial_arr
), sizes as (
    select cohort, count(*) as cohort_customers from base group by cohort
)
select a.cohort, a.months, s.cohort_customers,
       count(*)                                                      as customers_reached,
       count(*) = s.cohort_customers                                 as is_complete,
       round(sum(a.initial_arr), 2)                                  as initial_arr,
       round(sum(least(a.arr, a.initial_arr)) / sum(a.initial_arr), 4) as gross_retention,
       round(sum(a.arr) / sum(a.initial_arr), 4)                     as net_retention
from arr_at a join sizes s using (cohort)
group by a.cohort, a.months, s.cohort_customers;

-- Customers who signed before the data starts, by contract-start year, indexed to their ARR on Nov 30, 2024.
-- They are SURVIVORS: anyone who left earlier isn't in the data. Read this as "what happened over the window",
-- not as retention since they first signed.
create view v_retention_cohort_legacy with (security_invoker = true) as
with base as (
    select m.account_id, m.movement_date as opening_date, m.arr_delta as initial_arr,
           extract(year from d.contract_start)::int as start_year
    from arr_movements m join v_customer_dims d using (account_id)
    where m.movement_type = 'opening'
), arr_at as (
    select b.start_year, n.months, b.account_id, b.initial_arr, sum(m.arr_delta) as arr
    from base b
    cross join (values (0), (3), (6), (9), (12), (18), (24)) n (months)
    join arr_movements m on m.account_id = b.account_id
                        and m.movement_date <= (b.opening_date + make_interval(months => n.months))::date
    group by b.start_year, n.months, b.account_id, b.initial_arr
)
select start_year, months, count(*) as customers,
       round(sum(initial_arr), 2)                                  as initial_arr,
       round(sum(least(arr, initial_arr)) / sum(initial_arr), 4)   as gross_retention,
       round(sum(arr) / sum(initial_arr), 4)                       as net_retention
from arr_at
group by start_year, months;
