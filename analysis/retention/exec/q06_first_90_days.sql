-- Q6. What usage in the first 90 days best predicts expansion?
-- Customers: started inside the data and reached their first renewal (so we know the outcome).
-- Behavior: averages over their first 3 usage months. Expanded = more seats now than at the start.
-- effect_size = gap between the groups in standard deviations. |t| under 2 is what chance produces; with four
-- behaviors tested, one near 2 would still be weak evidence.
with cust as (
    select d.account_id, d.contract_start, a.seats_purchased as seats_now
    from v_customer_dims d join accounts a on a.id = d.account_id cross join v_retention_calendar k
    where d.contract_start >= k.window_start and d.contract_start + interval '12 months' <= k.as_of
), first90 as (
    select c.account_id, c.seats_now > min(u.seats_purchased) as expanded,
           avg(u.active_users::numeric / u.seats_purchased)   as seat_utilization,
           avg(u.logins::numeric / u.active_users)            as logins_per_user,
           avg(u.dispatch_board_adoption)                     as dispatch_board_adoption,
           avg(u.mobile_app_adoption)                         as mobile_app_adoption
    from cust c join product_usage_monthly u on u.account_id = c.account_id
         and u.month < date_trunc('month', c.contract_start) + interval '3 months'
    group by c.account_id, c.seats_now
), long as (
    select f.expanded, v.behavior, v.x::float8 as x from first90 f
    cross join lateral (values ('Seat utilization', seat_utilization), ('Logins per active user', logins_per_user),
        ('Dispatch board adoption', dispatch_board_adoption), ('Mobile app adoption', mobile_app_adoption)) v (behavior, x)
), s as (
    select behavior,
           count(*) filter (where expanded) as n1, count(*) filter (where not expanded) as n0,
           avg(x) filter (where expanded) as m1, avg(x) filter (where not expanded) as m0,
           var_samp(x) filter (where expanded) as v1, var_samp(x) filter (where not expanded) as v0
    from long group by behavior
)
select behavior, n1 as expanded, n0 as did_not, round(m1::numeric, 3) as avg_expanded, round(m0::numeric, 3) as avg_did_not,
       round(((m1 - m0) / sqrt((v1 + v0) / 2))::numeric, 2)        as effect_size,
       round(((m1 - m0) / sqrt(v1 / n1 + v0 / n0))::numeric, 2)    as t_stat
from s
order by abs((m1 - m0) / sqrt(v1 / n1 + v0 / n0)) desc;
