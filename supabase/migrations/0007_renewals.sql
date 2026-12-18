-- One renewal list for everyone: the dashboard, the Slack alert, the memo and the forecast all read this view.
-- View only: no stored data is added or changed. Reads base tables, because 0005 and 0006 drop their views on re-run.
--
-- One row per active customer renewing in the 180 days after the snapshot date. why_listed says why an account needs
-- a person now (null = no known reason, so it is in the forecast but not on the list):
--   red score         health score below 50
--   customer told us  score is fine, but the latest support or CSM conversation was read as medium or high risk
--   size only         $250k+ renewing within 120 days; no known risk, and that is not the same as no risk
-- The $250k line was chosen after seeing last year's losses. Treat it as a working cutoff.

drop view if exists v_upcoming_renewals;

create view v_upcoming_renewals with (security_invoker = true) as
-- the snapshot date, and the last usage month each account is judged on
with cal as (
    select max(month) as last_month, (max(month) + interval '1 month')::date - 1 as as_of from product_usage_monthly
),
-- the latest reading of each customer's latest support or CSM conversation
talk as (
    select distinct on (c.account_id) c.account_id, c.id as conversation_id, c.occurred_at, i.churn_risk,
           i.insight ->> 'churn_risk_reason' as churn_risk_reason
    from conversations c
    join conversation_insights i on i.content_hash = c.content_hash
    where c.kind <> 'sales_call'
    order by c.account_id, c.occurred_at desc, i.extracted_at desc
),
renewing as (
    select a.id as account_id, a.name as account_name, a.segment, a.arr, a.renewal_date, cal.as_of,
           a.renewal_date - cal.as_of as days_left, csm.full_name as csm,
           h.band as health_band, h.score as health_score, h.reason as health_reason,
           u.active_users, u.seats_purchased as seats,
           t.conversation_id, t.occurred_at as last_conversation, t.churn_risk as conversation_risk, t.churn_risk_reason
    from accounts a
    cross join cal
    join product_usage_monthly u on u.account_id = a.id and u.month = cal.last_month
    left join account_health h on h.account_id = a.id and h.month = cal.last_month
    left join team_members csm on csm.id = a.csm_id
    left join talk t on t.account_id = a.id
    where a.status = 'active' and a.renewal_date > cal.as_of and a.renewal_date <= cal.as_of + 180
)
select r.*,
       case when health_band = 'red' then 'red score'
            when conversation_risk in ('medium', 'high') then 'customer told us'
            when arr >= 250000 and days_left <= 120 then 'size only' end    as why_listed,
       seats - active_users                                                 as idle_seats,
       round(arr * (seats - active_users) / seats)                          as idle_seat_arr,   -- what a seat cut could cost
       round(arr / days_left)                                               as arr_per_day_left -- big and soon comes first
from renewing r;
