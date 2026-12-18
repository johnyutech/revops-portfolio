-- Q10. Which healthy-looking renewals carry risk the health score can't see?
-- Green on the health score, but the latest customer conversation was read as medium or high churn risk.
select h.account_name, h.segment, h.arr, h.renewal_date, h.csm, h.score as health_score, c.churn_risk as conversation_risk,
       c.churn_risk_reason as why, c.conversation_id
from v_account_health h join v_churn_risk_accounts c on c.account_id = h.account_id
where h.band = 'green' and c.churn_risk in ('medium', 'high')
order by h.renewal_date;
