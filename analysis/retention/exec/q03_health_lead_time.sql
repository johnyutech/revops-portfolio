-- Q3. How early does the health score flag customers that later churn?
-- Warning starts at the first month of the unbroken run of red scores that ends in the last full month before churn.
-- Each month is scored after it closes, so lead time counts from that month's end to the churn date.
-- Missed = not red in the last full month before churn.
with churned as (
    select account_id, account_name, segment, arr, churn_date, date_trunc('month', churn_date)::date as churn_month
    from v_customer_dims where churn_date is not null
), last_ok as (   -- latest month before churn that was NOT red
    select c.account_id, max(h.month) as month
    from churned c join account_health h on h.account_id = c.account_id and h.month < c.churn_month and h.band <> 'red'
    group by c.account_id
), flagged as (
    select c.*, (select min(h.month) from account_health h
                 where h.account_id = c.account_id and h.month < c.churn_month
                   and h.month > coalesce(l.month, '1900-01-01')) as first_red
    from churned c left join last_ok l using (account_id)
), lead as (
    select *, churn_date - (first_red + interval '1 month')::date + 1 as lead_days from flagged
)
select g.scope,
       count(*)                                                        as churned_customers,
       count(*) filter (where first_red is null)                       as missed,
       percentile_cont(0.5) within group (order by lead_days)          as median_lead_days,
       min(lead_days) as min_lead_days, max(lead_days)                 as max_lead_days,
       count(*) filter (where lead_days >= 30)                         as warned_30_days,
       count(*) filter (where lead_days >= 60)                         as warned_60_days,
       count(*) filter (where lead_days >= 90)                         as warned_90_days
from lead cross join lateral (values ('All churned'), (case when arr >= 250000 then '$250k+ accounts' end)) g (scope)
where g.scope is not null
group by g.scope
order by churned_customers desc;
