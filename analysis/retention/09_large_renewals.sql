-- How often we lose $250k+ renewals, and how many are coming
--
-- Past = contract anniversaries in the trailing 12 months. Next = renewals within 120 days of the snapshot.
-- ARR is at the renewal (before any expansion that renewal brought). The $250k line was chosen after seeing the losses
-- in q07, so treat it as a working cutoff, not a tested threshold.
with past as (
    select d.account_id, d.csm, d.churn_date is not null as lost,
           (select sum(m.arr_delta) from arr_movements m where m.account_id = d.account_id and m.movement_date < r.renewed_on) as arr
    from v_customer_dims d cross join v_retention_calendar k cross join generate_series(1, 6) n
    cross join lateral (select (d.contract_start + make_interval(years => n))::date as renewed_on) r
    where r.renewed_on between k.ttm_start and k.as_of and (d.churn_date is null or r.renewed_on <= d.churn_date)
)
select 'last 12 months' as period, csm, count(*) as renewals, count(*) filter (where lost) as lost,
       round(sum(arr)) as arr_up, round(coalesce(sum(arr) filter (where lost), 0)) as arr_lost
from past where arr >= 250000 group by csm
union all
select 'next 120 days', d.csm, count(*), null, round(sum(d.arr)), null
from v_customer_dims d cross join v_retention_calendar k
where d.status = 'active' and d.arr >= 250000 and d.renewal_date > k.as_of and d.renewal_date <= k.as_of + 120
group by d.csm
order by period desc, csm;
