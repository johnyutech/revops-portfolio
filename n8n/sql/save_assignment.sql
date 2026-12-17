-- $1 = routed lead JSON. In one statement: create or update the contact and write the
-- audit-log row. New web leads get the next con_ id; existing contacts only get their
-- owner, account link, lifecycle stage and score updated (their other fields are untouched).
with l as (select $1::jsonb as j),
up as (
    insert into contacts as c (
        id, first_name, last_name, title, email, company_name, company_domain, company_employees,
        state, account_id, owner_id, lead_source, lifecycle_stage, created_at, lead_score, lead_grade, routed_at)
    select coalesce(j->>'contact_id', 'con_' || lpad(nextval('contact_id_seq')::text, 5, '0')),
           j#>>'{store,first_name}', j#>>'{store,last_name}', j#>>'{store,title}', j#>>'{store,email}',
           j#>>'{store,company_name}', j#>>'{store,company_domain}', (j#>>'{store,company_employees}')::int,
           j#>>'{store,state}', j#>>'{account,id}', j->>'owner_id', j#>>'{store,lead_source}',
           j->>'lifecycle_stage', (j->>'received_at')::timestamptz, (j->>'score')::int, j->>'grade', now()
    from l
    where j->>'route' <> 'rejected'
    on conflict (id) do update set
        owner_id        = coalesce(excluded.owner_id, c.owner_id),
        account_id      = coalesce(c.account_id, excluded.account_id),
        lifecycle_stage = excluded.lifecycle_stage,
        lead_score      = excluded.lead_score,
        lead_grade      = excluded.lead_grade,
        routed_at       = excluded.routed_at
    returning c.id
),
log as (
    insert into lead_routing_log (
        contact_id, trigger_source, route, assigned_owner_id, rotation_slot, notify_csm_id, segment, lead_score,
        lead_grade, reason, duplicate_of, cleaned_fields, payload, received_at)
    select (select id from up), j->>'trigger_source', j->>'route', j->>'owner_id', (j->>'rotation_slot')::bigint, j->>'csm_id',
           j->>'segment', (j->>'score')::int, j->>'grade', j->>'reason', j#>>'{duplicate,id}',
           coalesce(j->'cleaned_fields', '[]'::jsonb), j->'payload', (j->>'received_at')::timestamptz
    from l
    returning id, contact_id
)
select l.j || jsonb_build_object(
           'contact_id', log.contact_id,
           'log_id',     log.id,
           'owner_name', (select full_name from team_members where id = l.j->>'owner_id'),
           'csm_name',   (select full_name from team_members where id = l.j->>'csm_id')) as lead
from l, log;
