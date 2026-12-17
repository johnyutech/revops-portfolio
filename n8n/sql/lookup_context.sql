-- $1 = lead JSON. Adds the matching account (by company domain) and the earliest
-- existing contact that looks like the same person (same email ignoring case and
-- +alias, or same name at the same company domain).
with l as (select $1::jsonb as j),
acc as (
    select a.id, a.name, a.owner_id, a.csm_id, a.status, a.segment
    from accounts a, l
    where a.domain = l.j->>'domain'
    limit 1
),
dup as (
    select c.id, c.owner_id,
           case when regexp_replace(lower(trim(c.email)), '\+[^@]*@', '@') = l.j->>'email_norm'
                then 'same email' else 'same name and company' end as match_type
    from contacts c, l
    where c.id < coalesce(l.j->>'contact_id', 'con_99999')   -- only earlier records count as the original
      and (
            (c.email is not null and regexp_replace(lower(trim(c.email)), '\+[^@]*@', '@') = l.j->>'email_norm')
         or (lower(trim(c.first_name)) = l.j->>'first_norm'
             and lower(trim(c.last_name)) = l.j->>'last_norm'
             and lower(c.company_domain) = l.j->>'domain')
      )
    order by c.id
    limit 1
)
select l.j || jsonb_build_object(
           'account',   (select to_jsonb(acc) from acc),
           'duplicate', (select to_jsonb(dup) from dup)) as lead
from l;
