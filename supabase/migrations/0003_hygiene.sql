-- Week 3: CRM hygiene bot. Run history, an audit row for every write to HubSpot,
-- and the review queue (one row per issue, so a HubSpot task is created only once).
-- These tables track HubSpot state, so reloading the seed data does not clear them.

create table if not exists hygiene_runs (
    id                bigserial primary key,
    started_at        timestamptz not null default now(),
    finished_at       timestamptz,
    braked            boolean not null default false,
    counts            jsonb not null default '{}',     -- fixes by category, tasks created, merges, ...
    open_findings     integer,                          -- records with an open finding after the run
    quality_score     numeric(5, 2),                    -- % of HubSpot records with no open finding
    pipeline_at_risk  numeric(14, 2),                   -- open pipeline $ that is stale or past due
    pipeline_open     numeric(14, 2)
);

create table if not exists hygiene_changes (
    id           bigserial primary key,
    run_id       bigint not null references hygiene_runs (id) on delete cascade,
    object       text not null,                         -- contacts | companies | deals
    record_sid   text not null,                         -- supabase_id of the record
    hs_id        text not null,
    property     text not null,                         -- e.g. state, or association:company, or merge
    before       text,
    after        text,
    category     text not null,                         -- state | title | name | account_link | merge
    changed_at   timestamptz not null default now()
);
create index if not exists idx_hygiene_changes_run on hygiene_changes (run_id);
create index if not exists idx_hygiene_changes_record on hygiene_changes (record_sid);

create table if not exists hygiene_queue (
    id            bigserial primary key,
    record_sid    text not null,                        -- supabase_id, or "<survivor>|<loser>" for duplicates
    issue_type    text not null check (issue_type in
                    ('duplicate', 'loss_reason', 'no_amount', 'stale', 'past_due', 'no_owner')),
    object        text not null,
    hs_record_id  text,                                 -- for duplicates: the survivor's id (updated after a merge)
    task_id       text,
    status        text not null default 'open' check (status in
                    ('open', 'merged', 'kept', 'resolved', 'rejected', 'no_longer_needed')),
    detail        jsonb not null default '{}',
    opened_run    bigint references hygiene_runs (id) on delete set null,
    opened_at     timestamptz not null default now(),
    closed_at     timestamptz,
    unique (record_sid, issue_type)
);
create index if not exists idx_hygiene_queue_status on hygiene_queue (status);

alter table hygiene_runs    enable row level security;
alter table hygiene_changes enable row level security;
alter table hygiene_queue   enable row level security;
