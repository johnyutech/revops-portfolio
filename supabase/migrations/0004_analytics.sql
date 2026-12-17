-- Week 4: analytics layer for the pipeline dashboard and the customer health score.
-- Views are the single data source for the code dashboard now and Tableau later.

-- One row per opportunity, with the fields every pipeline chart needs.
create or replace view v_deal_facts as
select
    o.id,
    o.account_id,
    a.name                                  as account_name,
    o.owner_id,
    t.full_name                             as rep,
    o.segment,
    o.source,
    o.tier,
    o.stage,
    o.amount,
    o.created_date,
    o.close_date,
    o.last_activity_date,
    o.is_closed,
    o.is_won,
    o.loss_reason,
    (o.close_date - o.created_date)         as cycle_days,
    extract(year from o.close_date)::int    as close_year,
    extract(quarter from o.close_date)::int as close_quarter,
    to_char(o.close_date, 'YYYY-"Q"Q')      as close_yq
from opportunities o
join accounts a on a.id = o.account_id
join team_members t on t.id = o.owner_id;

-- Monthly health score per account, written by src/health_score.py (one row per account per month scored).
create table if not exists account_health (
    account_id        text not null references accounts (id),
    month             date not null,            -- usage month scored (first day of month)
    score             smallint not null check (score between 0 and 100),
    band              text not null check (band in ('green', 'yellow', 'red')),
    utilization       numeric(5, 3),            -- active users / seats, latest month
    usage_trend       numeric(5, 3),            -- latest active users / average of 3 months a quarter earlier
    adoption          numeric(5, 3),            -- mean of the three feature adoption rates
    tickets_90d       integer not null,
    high_tickets_90d  integer not null,         -- High + Urgent
    csat_90d          numeric(3, 2),            -- null when no rated tickets
    reason            text not null,            -- biggest drag on the score, in plain English
    scored_at         timestamptz not null default now(),
    primary key (account_id, month)
);

-- Latest score per active account, with the renewal and the people who own it.
create or replace view v_account_health as
select distinct on (h.account_id)
    h.account_id,
    a.name             as account_name,
    a.segment,
    a.tier,
    a.arr,
    a.renewal_date,
    ae.full_name       as ae,
    csm.full_name      as csm,
    h.month,
    h.score,
    h.band,
    h.utilization,
    h.usage_trend,
    h.adoption,
    h.tickets_90d,
    h.high_tickets_90d,
    h.csat_90d,
    h.reason
from account_health h
join accounts a on a.id = h.account_id
left join team_members ae  on ae.id  = a.owner_id
left join team_members csm on csm.id = a.csm_id
where a.status = 'active'
order by h.account_id, h.month desc;
