-- Accounts to work now: red on the health score, or green but flagged medium/high risk in a conversation
--
-- Window: renewals in the next two quarters (6 months from the snapshot date).
-- The conversation flag is an AI reading of the latest support or CSM conversation on the account.
-- arr_per_day_left puts big renewals that are close first.
select h.account_id, h.account_name, h.segment, h.arr, h.renewal_date, h.renewal_date - k.as_of as days_left,
       h.csm, h.band as health_band, h.score as health_score, c.churn_risk as conversation_risk,
       coalesce(c.churn_risk_reason, h.reason) as why,
       case when h.band = 'red' then 'health score' else 'conversation only' end as found_by,
       c.conversation_id, round(h.arr / (h.renewal_date - k.as_of)) as arr_per_day_left
from v_account_health h
cross join v_retention_calendar k
left join v_churn_risk_accounts c on c.account_id = h.account_id
where h.renewal_date <= k.as_of + interval '6 months'
  and (h.band = 'red' or c.churn_risk in ('medium', 'high'))
order by arr_per_day_left desc;
