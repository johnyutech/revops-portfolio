-- Would the forecast rule have worked before?
--
-- Takes five back-to-back 120-day windows ending Nov 30, 2026. For each: score accounts with the last full month known
-- on the snapshot date, then see which renewals in the next 120 days were lost.
-- Below green means red or yellow. Losing every one of them is NOT realistic: the simulation gives nearly every
-- departing customer the same three-month usage decline. With real customers some red accounts would stay.
with windows as (
    select k.as_of - 120 * n as snapshot, k.as_of - 120 * (n - 1) as window_end
    from v_retention_calendar k cross join generate_series(1, 5) n
), renewals as (   -- every contract anniversary in a window, with the ARR that was up that day
    select w.*, d.account_id, d.churn_date is not distinct from x.renewed_on as lost,
           (select sum(m.arr_delta) from arr_movements m
            where m.account_id = d.account_id and m.movement_date < x.renewed_on) as arr
    from windows w
    cross join v_customer_dims d
    cross join lateral (select (d.contract_start + make_interval(years => y))::date as renewed_on
                        from generate_series(1, 10) y) x
    where x.renewed_on > w.snapshot and x.renewed_on <= w.window_end
      and (d.churn_date is null or x.renewed_on <= d.churn_date)
), scored as (     -- what the health score said on the snapshot date, not what we know now
    select r.*, coalesce(h.band, 'not scored yet') as band
    from renewals r
    left join lateral (select band from account_health h
                       where h.account_id = r.account_id and (h.month + interval '1 month')::date - 1 <= r.snapshot
                       order by h.month desc limit 1) h on true
)
select snapshot, window_end, count(*) as renewals, round(sum(arr)) as arr_up,
       count(*) filter (where band in ('red', 'yellow'))                    as below_green,
       count(*) filter (where band in ('red', 'yellow') and lost)           as below_green_lost,
       count(*) filter (where band = 'green')                               as green,
       count(*) filter (where band = 'green' and lost)                      as green_lost,
       round(100 * coalesce(sum(arr) filter (where band = 'green' and lost), 0)
             / sum(arr) filter (where band = 'green'), 1)                   as pct_green_arr_lost,
       round(100 * (1 - coalesce(sum(arr) filter (where lost), 0) / sum(arr)), 1) as pct_arr_kept
from scored
group by snapshot, window_end
order by snapshot;
