-- Q9. What is saving the at-risk accounts worth?
-- There is no save-rate history in the data, so these are SCENARIOS, not a forecast.
-- Baseline assumes every account on the action list is lost; each row saves a share of that ARR.
-- grr_points = saved ARR as points of today's active ARR.
with risk as (
    select sum(h.arr) as arr, count(*) as accounts,
           sum(h.arr) filter (where h.arr >= 250000) as big_arr, count(*) filter (where h.arr >= 250000) as big_accounts
    from v_account_health h cross join v_retention_calendar k
    left join v_churn_risk_accounts c on c.account_id = h.account_id
    where h.renewal_date <= k.as_of + interval '6 months' and (h.band = 'red' or c.churn_risk in ('medium', 'high'))
), active as (select sum(arr) as arr from accounts where status = 'active')
select s.scenario, r.accounts, r.arr as arr_at_risk, round(s.share * r.arr + s.big * r.big_arr) as arr_saved,
       round(100 * (s.share * r.arr + s.big * r.big_arr) / a.arr, 1) as grr_points
from risk r cross join active a
cross join (values (1, 'Save 25% of the ARR', 0.25, 0), (2, 'Save 50% of the ARR', 0.50, 0),
                   (3, 'Save only the $250k+ accounts', 0, 1), (4, 'Save all of it', 1.0, 0)) s (ord, scenario, share, big)
order by s.ord;
