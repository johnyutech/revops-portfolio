-- Routelark RevOps data foundation: core schema
-- Idempotent: safe to run more than once.
-- Some "required" business fields are nullable on purpose: the dataset plants
-- missing values for the Week 3 CRM hygiene bot to find.

create table if not exists team_members (
    id           text primary key,              -- tm_01
    full_name    text not null,
    email        text not null unique,
    role         text not null check (role in ('AE', 'CSM')),
    segment      text not null check (segment in ('SMB', 'Mid-Market', 'Enterprise')),
    hire_date    date not null
);

create table if not exists accounts (
    id               text primary key,          -- acc_0001
    name             text not null,
    domain           text not null unique,
    industry         text,                       -- nullable: planted gaps
    employee_count   integer not null check (employee_count > 0),
    region           text not null,
    state            text,                       -- mixed codes/names (planted)
    segment          text not null check (segment in ('SMB', 'Mid-Market', 'Enterprise')),
    status           text not null check (status in ('prospect', 'active', 'churned')),
    tier             text check (tier in ('Starter', 'Growth', 'Scale')),
    seats_purchased  integer,
    arr              numeric(12, 2),
    contract_start   date,
    renewal_date     date,
    churn_date       date,
    owner_id         text references team_members (id),   -- AE; nullable: planted gaps
    csm_id           text references team_members (id),
    created_at       date not null,
    check (status = 'prospect' or (tier is not null and arr is not null and contract_start is not null)),
    check (status <> 'churned' or churn_date is not null)
);

create table if not exists contacts (
    id               text primary key,          -- con_00001
    first_name       text,
    last_name        text,
    title            text,                       -- inconsistent casing (planted)
    email            text,                       -- nullable: planted gaps
    company_name     text,
    company_domain   text,
    company_employees integer,                   -- self-reported, used by lead routing
    state            text,
    account_id       text references accounts (id),       -- null = lead with no account yet
    owner_id         text references team_members (id),   -- null = unassigned (routing queue)
    lead_source      text check (lead_source in ('Inbound Web', 'Outbound', 'Partner', 'Event', 'Paid')),
    lifecycle_stage  text not null check (lifecycle_stage in
                       ('subscriber', 'lead', 'marketingqualifiedlead', 'salesqualifiedlead',
                        'opportunity', 'customer', 'other')),
    created_at       timestamptz not null
);

create table if not exists opportunities (
    id                  text primary key,       -- opp_0001
    account_id          text not null references accounts (id),
    primary_contact_id  text references contacts (id),
    owner_id            text not null references team_members (id),
    name                text not null,
    stage               text not null check (stage in
                          ('Prospecting', 'Discovery', 'Demo', 'Proposal', 'Negotiation',
                           'Closed Won', 'Closed Lost')),
    amount              numeric(12, 2),          -- nullable: planted gaps
    tier                text check (tier in ('Starter', 'Growth', 'Scale')),
    segment             text not null check (segment in ('SMB', 'Mid-Market', 'Enterprise')),
    source              text not null check (source in ('Inbound Web', 'Outbound', 'Partner', 'Event', 'Paid')),
    created_date        date not null,
    close_date          date not null,           -- expected close date if still open
    last_activity_date  date not null,
    is_closed           boolean not null,
    is_won              boolean not null,
    loss_reason         text,
    check (close_date >= created_date)
);

create table if not exists product_usage_monthly (
    account_id                 text not null references accounts (id),
    month                      date not null,    -- first day of month
    seats_purchased            integer not null,
    active_users               integer not null,
    logins                     integer not null,
    dispatch_board_adoption    numeric(4, 3) not null,  -- share of active users, 0-1
    mobile_app_adoption        numeric(4, 3) not null,
    route_optimization_adoption numeric(4, 3) not null,
    primary key (account_id, month)
);

create table if not exists support_tickets (
    id            text primary key,              -- tkt_00001
    account_id    text not null references accounts (id),
    contact_id    text references contacts (id),
    subject       text not null,
    created_at    timestamptz not null,
    resolved_at   timestamptz,                   -- null = still open
    priority      text not null check (priority in ('Low', 'Medium', 'High', 'Urgent')),
    category      text not null check (category in
                    ('Bug', 'How-To', 'Billing', 'Integration', 'Feature Request', 'Outage')),
    csat          smallint check (csat between 1 and 5)
);

-- Indexes: every foreign key plus the columns the dashboards and bots filter on
create index if not exists idx_accounts_owner        on accounts (owner_id);
create index if not exists idx_accounts_csm          on accounts (csm_id);
create index if not exists idx_accounts_status       on accounts (status, segment);
create index if not exists idx_accounts_renewal      on accounts (renewal_date);
create index if not exists idx_contacts_account      on contacts (account_id);
create index if not exists idx_contacts_owner        on contacts (owner_id);
create index if not exists idx_contacts_email        on contacts (lower(email));
create index if not exists idx_contacts_domain       on contacts (company_domain);
create index if not exists idx_contacts_source       on contacts (lead_source);
create index if not exists idx_opps_account          on opportunities (account_id);
create index if not exists idx_opps_contact          on opportunities (primary_contact_id);
create index if not exists idx_opps_owner            on opportunities (owner_id);
create index if not exists idx_opps_stage            on opportunities (stage);
create index if not exists idx_opps_source           on opportunities (source);
create index if not exists idx_opps_close_date       on opportunities (close_date);
create index if not exists idx_opps_last_activity    on opportunities (last_activity_date) where not is_closed;
create index if not exists idx_tickets_account       on support_tickets (account_id, created_at);
create index if not exists idx_tickets_contact       on support_tickets (contact_id);

-- Supabase exposes the public schema over its REST API. Turn on row-level security
-- with no policies so the anon/authenticated API keys cannot read this data;
-- direct Postgres connections (what these scripts use) are unaffected.
alter table team_members          enable row level security;
alter table accounts              enable row level security;
alter table contacts              enable row level security;
alter table opportunities         enable row level security;
alter table product_usage_monthly enable row level security;
alter table support_tickets       enable row level security;
