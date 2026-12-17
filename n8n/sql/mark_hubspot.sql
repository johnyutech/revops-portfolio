-- $1 = lead JSON, $2 = synced ok (true/false), $3 = error text or '-'
with u as (
    update lead_routing_log
    set hubspot_synced = $2::boolean, error = nullif($3, '-')
    where id = ($1::jsonb->>'log_id')::bigint
)
select $1::jsonb as lead;
