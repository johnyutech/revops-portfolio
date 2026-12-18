-- The renewal list: every account that needs a person now, most urgent first
--
-- Three ways onto it: a red health score, a risk the customer told us about, or $250k+ renewing within 120 days.
-- Order is ARR per day left, so big renewals that are close come first. Definitions: 0007_renewals.sql.
-- "size only" accounts have no known problem. They are listed because nobody has asked.
select account_id, account_name, segment, arr, renewal_date, days_left, csm, why_listed, health_band, health_score,
       health_reason, active_users, seats, idle_seats, idle_seat_arr, last_conversation, churn_risk_reason,
       arr_per_day_left
from v_upcoming_renewals
where why_listed is not null
order by arr_per_day_left desc, account_id;
