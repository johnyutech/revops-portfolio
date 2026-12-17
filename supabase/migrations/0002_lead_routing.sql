-- Week 2: lead routing (n8n). Idempotent.

-- New inbound leads get IDs after the 2,000 generated contacts: con_02001, con_02002, ...
create sequence if not exists contact_id_seq start 2001;

-- Routing outcome stored on the contact itself
alter table contacts add column if not exists lead_score smallint check (lead_score between 0 and 100);
alter table contacts add column if not exists lead_grade text check (lead_grade in ('Hot', 'Warm', 'Cold'));
alter table contacts add column if not exists routed_at  timestamptz;

-- Round-robin position per segment. Incremented atomically, so it survives restarts
-- and two leads can never get the same "next rep" slot.
create table if not exists routing_state (
    segment  text primary key check (segment in ('SMB', 'Mid-Market', 'Enterprise')),
    counter  bigint not null default 0
);
insert into routing_state (segment) values ('SMB'), ('Mid-Market'), ('Enterprise')
on conflict (segment) do nothing;

-- Audit trail: one row per routing decision
create table if not exists lead_routing_log (
    id                 bigserial primary key,
    contact_id         text references contacts (id) on delete cascade,  -- null for rejected leads
    trigger_source     text not null check (trigger_source in ('webhook', 'backlog_sweep')),
    route              text not null check (route in
                         ('existing_customer', 'existing_prospect', 'duplicate', 'round_robin',
                          'needs_enrichment', 'nurture', 'rejected')),
    assigned_owner_id  text references team_members (id),
    rotation_slot      bigint,                         -- round-robin position used, if any
    notify_csm_id      text references team_members (id),
    segment            text check (segment in ('SMB', 'Mid-Market', 'Enterprise')),
    lead_score         smallint,
    lead_grade         text,
    reason             text not null,
    duplicate_of       text references contacts (id) on delete set null,
    cleaned_fields     jsonb not null default '[]',   -- what intake normalization changed
    payload            jsonb,                          -- the lead as received
    received_at        timestamptz not null,
    routed_at          timestamptz not null default now(),
    hubspot_synced     boolean not null default false,
    slack_notified     boolean not null default false,
    error              text
);
alter table lead_routing_log add column if not exists rotation_slot bigint;
create index if not exists idx_routing_log_contact on lead_routing_log (contact_id);
create index if not exists idx_routing_log_owner   on lead_routing_log (assigned_owner_id);
create index if not exists idx_routing_log_time    on lead_routing_log (routed_at);
create index if not exists idx_contacts_unrouted   on contacts (id) where owner_id is null and routed_at is null;

alter table routing_state    enable row level security;
alter table lead_routing_log enable row level security;
