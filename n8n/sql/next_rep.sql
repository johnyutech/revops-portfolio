-- $1 = lead JSON with "segment". Atomically takes the next round-robin slot for the
-- segment and returns the AE in that slot (AEs ordered by id).
with l as (select $1::jsonb as j),
slot as (
    update routing_state
    set counter = counter + 1
    where segment = (select j->>'segment' from l)
    returning counter - 1 as n
),
reps as (
    select id, row_number() over (order by id) - 1 as idx, count(*) over () as total
    from team_members
    where role = 'AE' and segment = (select j->>'segment' from l)
)
select l.j || jsonb_build_object('owner_id', reps.id, 'rotation_slot', slot.n) as lead
from l, slot, reps
where reps.idx = slot.n % reps.total;
