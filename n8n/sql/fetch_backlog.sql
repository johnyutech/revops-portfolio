-- Unrouted backlog: contacts with no owner that routing has never processed.
select to_jsonb(c) as contact
from contacts c
where c.owner_id is null and c.routed_at is null
order by c.id
limit 250;
