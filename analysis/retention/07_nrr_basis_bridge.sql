-- Why NRR would differ if we used signed deal amounts: the bridge from the published number
--
-- Published basis: earlier ARR is rebuilt from seats, so a price change at renewal is invisible.
-- Signed basis: where the customer's first contract is on file and seats hadn't changed before the window,
-- use the signed amount as starting ARR instead. The difference is price change that the seat method hides.
-- Not bridged: 3 customers renewed and added seats in late Nov 2026, after the last usage month, so their small
-- expansion (about $20k) isn't counted on either basis.
with first_seats as (
    select distinct on (account_id) account_id, seats_purchased as seats
    from product_usage_monthly order by account_id, month
), start_seats as (
    select distinct on (u.account_id) u.account_id, u.seats_purchased as seats
    from product_usage_monthly u cross join v_retention_calendar k
    where u.month <= k.ttm_start order by u.account_id, u.month desc
), b as (
    select t.account_id, t.start_arr, t.churn_arr, t.end_arr,
           case when d.signed_arr is not null and s.seats = f.seats then d.signed_arr else t.start_arr end as signed_start
    from v_retention_ttm_account t
    join v_customer_dims d using (account_id)
    join first_seats f using (account_id)
    join start_seats s using (account_id)
)
select round(sum(start_arr))                                              as start_arr_published,
       round(sum(signed_start))                                           as start_arr_signed,
       round(sum(signed_start - start_arr))                               as start_arr_gap,
       count(*) filter (where abs(signed_start - start_arr) > 1)          as accounts_that_differ,
       round(sum(end_arr) / sum(start_arr), 4)                            as nrr_published,
       round(sum(end_arr) / sum(signed_start), 4)                         as nrr_signed,
       round(1 + sum(churn_arr) / sum(start_arr), 4)                      as grr_published,
       count(*) filter (where churn_arr = 0 and end_arr < signed_start - 1) as accounts_down_on_price,
       round(sum(end_arr - signed_start) filter (where churn_arr = 0 and end_arr < signed_start - 1)) as hidden_contraction
from b;
