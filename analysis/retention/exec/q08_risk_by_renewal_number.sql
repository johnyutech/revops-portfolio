-- Q8. Does churn risk drop after the first renewal?
-- Every contract anniversary in the data is one renewal decision. No churn is possible in the data before Mar 6, 2025,
-- so earlier anniversaries are left out instead of counting as 100% retention.
with renewals as (
    select d.account_id, d.segment, n as renewal_number, (d.contract_start + make_interval(years => n))::date as renewed_on, d.churn_date
    from v_customer_dims d cross join v_retention_calendar k cross join generate_series(1, 6) n
    where d.contract_start + make_interval(years => n) between date '2025-03-06' and k.as_of
      and (d.churn_date is null or d.contract_start + make_interval(years => n) <= d.churn_date)
)
select case when renewal_number = 1 then '1st renewal' when renewal_number = 2 then '2nd' else '3rd or later' end as renewal,
       count(*) as renewals, count(*) filter (where churn_date = renewed_on) as churned,
       round(count(*) filter (where churn_date = renewed_on)::numeric / count(*), 3) as churn_rate,
       round(avg((segment = 'SMB')::int), 2) as smb_share
from renewals
group by 1
order by 1;
