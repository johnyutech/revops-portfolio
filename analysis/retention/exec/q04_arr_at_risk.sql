-- Q4. How much ARR is at risk in the next 2 quarters, based on current health scores?
-- Next 2 quarters = the 6 months after the snapshot (Dec 1, 2026 to May 31, 2027), split at 3 months.
select case when h.renewal_date <= k.as_of + interval '3 months' then '0-3 months' else '4-6 months' end as renews_in,
       h.band, count(*) as accounts, sum(h.arr) as arr, max(h.renewal_date) as last_renewal
from v_account_health h cross join v_retention_calendar k
where h.renewal_date > k.as_of and h.renewal_date <= k.as_of + interval '6 months'
group by 1, 2
order by 1, 2;
