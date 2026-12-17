-- $1 = lead JSON, $2 = Slack message delivered (true/false)
with u as (
    update lead_routing_log
    set slack_notified = $2::boolean
    where id = ($1::jsonb->>'log_id')::bigint
)
select $1::jsonb as lead;
