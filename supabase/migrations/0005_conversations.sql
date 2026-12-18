-- Week 5: conversation intelligence. Transcripts, the AI's structured reading of each one (cached by a
-- content hash so a re-run never re-bills), run costs, the CRM write-back audit, and the dashboard views.
-- Like Week 3's tables, these are not cleared when the seed data is reloaded.

create table if not exists conversations (
    id              text primary key,                    -- conv_s001 (sales) / conv_c001 (support, CSM)
    kind            text not null check (kind in ('sales_call', 'support_ticket', 'csm_call')),
    call_type       text not null,                       -- discovery | demo | negotiation | ticket_thread | check_in
    opportunity_id  text,                                -- no foreign keys to the seed tables: load_supabase.py
    account_id      text not null,                       -- truncates them with CASCADE, which would wipe the
    ticket_id       text,                                -- paid-for extraction cache on every reload
    occurred_at     date not null,
    title           text not null,
    transcript      text not null,
    word_count      integer not null,
    content_hash    text not null,                       -- sha256 of the transcript
    loaded_at       timestamptz not null default now()
);
create index if not exists idx_conversations_opp on conversations (opportunity_id);
create index if not exists idx_conversations_account on conversations (account_id);

create table if not exists extraction_runs (
    id             bigserial primary key,
    started_at     timestamptz not null default now(),
    finished_at    timestamptz,
    model          text not null,
    prompt_version text not null,
    backend        text not null default 'claude-code',  -- claude-code (subagents) | api
    processed      integer not null default 0,           -- conversations sent to the API this run
    cached         integer not null default 0,           -- skipped: same hash, model and prompt already extracted
    failed         integer not null default 0,
    retries        integer not null default 0,
    input_tokens   bigint not null default 0,
    output_tokens  bigint not null default 0,
    cost_usd       numeric(10, 4),                      -- null on a subscription: no per-token bill
    tokens_note    text,
    stopped_reason text                                   -- e.g. max-cost reached
);

create table if not exists conversation_insights (
    content_hash      text not null,
    model             text not null,
    prompt_version    text not null,
    conversation_id   text not null references conversations (id) on delete cascade,
    run_id            bigint references extraction_runs (id) on delete set null,
    insight           jsonb not null,                    -- the validated extraction
    primary_objection text,
    sentiment         numeric(4, 3),
    churn_risk        text,
    confidence        numeric(4, 3),
    input_tokens      integer,                           -- null when the reader reports no per-call usage
    output_tokens     integer,
    cost_usd          numeric(10, 5),
    attempts          smallint not null default 1,       -- 2 = the first answer failed validation
    extracted_at      timestamptz not null default now(),
    primary key (content_hash, model, prompt_version)
);
create index if not exists idx_insights_conversation on conversation_insights (conversation_id);

-- One row per thing the write-back created in HubSpot (task, note, review task), so it is created once.
create table if not exists crm_actions (
    id               bigserial primary key,
    action_key       text not null unique,               -- e.g. conv_s012|task|0, conv_c004|note
    conversation_id  text not null references conversations (id) on delete cascade,
    object           text not null,                      -- tasks | notes
    hs_id            text,
    status           text not null default 'created',
    detail           jsonb not null default '{}',
    created_at       timestamptz not null default now()
);

-- Before/after of every AI property written to HubSpot, for audit and rollback.
create table if not exists crm_writeback_log (
    id          bigserial primary key,
    run_at      timestamptz not null default now(),
    object      text not null,                           -- deals | companies
    record_sid  text not null,
    hs_id       text not null,
    property    text not null,
    before      text,
    after       text,
    outcome     text not null                            -- written | unchanged | skipped_human_edit | review_task
);
create index if not exists idx_crm_writeback_record on crm_writeback_log (record_sid);

alter table conversations         enable row level security;
alter table extraction_runs       enable row level security;
alter table conversation_insights enable row level security;
alter table crm_actions           enable row level security;
alter table crm_writeback_log     enable row level security;

-- ---------------------------------------------------------------- views for the dashboard and reports
-- Dropped and recreated so a column change never fails on re-run (nothing depends on them).
drop view if exists v_loss_reason_audit, v_churn_risk_accounts, v_sentiment_monthly, v_competitor_outcomes,
    v_objections_by_segment_stage, v_conversation_insights;

-- One row per conversation with its latest extraction and the CRM context it belongs to.
create view v_conversation_insights as
select distinct on (c.id)
    c.id                                   as conversation_id,
    c.kind,
    c.call_type,
    c.occurred_at,
    c.title,
    c.opportunity_id,
    c.account_id,
    a.name                                 as account_name,
    coalesce(o.segment, a.segment)         as segment,
    a.status                               as account_status,
    a.arr,
    a.renewal_date,
    a.churn_date,
    o.stage,
    o.amount,
    o.source,
    o.is_closed,
    o.is_won,
    o.loss_reason,
    case when o.is_won then 'Closed Won' when o.is_closed then 'Closed Lost' else o.stage end as stage_group,
    i.model,
    i.prompt_version,
    i.primary_objection,
    i.sentiment,
    i.churn_risk,
    i.confidence,
    i.insight
from conversations c
join conversation_insights i on i.content_hash = c.content_hash
join accounts a on a.id = c.account_id
left join opportunities o on o.id = c.opportunity_id
order by c.id, i.extracted_at desc;

-- Objections by segment and stage, with the calls in each group as the denominator and the dollars attached.
create view v_objections_by_segment_stage as
with calls as (
    select segment, stage_group, count(*) as calls from v_conversation_insights where kind = 'sales_call' group by 1, 2
), obj as (
    select v.segment, v.stage_group, o.value ->> 'category' as category,
           count(distinct v.conversation_id) as conversations,
           sum(v.amount) filter (where not v.is_closed) as open_pipeline,
           sum(v.amount) filter (where v.is_closed and not v.is_won) as lost_amount
    from v_conversation_insights v, jsonb_array_elements(v.insight -> 'objections') o
    where v.kind = 'sales_call'
    group by 1, 2, 3
)
select obj.*, calls.calls, round(obj.conversations::numeric / calls.calls, 3) as share_of_calls
from obj join calls using (segment, stage_group);

-- Win rate of deals where each competitor was under evaluation, against deals with no competitor named.
create view v_competitor_outcomes as
with ev as (
    select distinct v.opportunity_id, c.value ->> 'name' as competitor, v.is_closed, v.is_won, v.amount
    from v_conversation_insights v, jsonb_array_elements(v.insight -> 'competitors_mentioned') c
    where v.kind = 'sales_call' and c.value ->> 'context' = 'evaluating'
), no_comp as (
    select v.opportunity_id, '(no competitor)' as competitor, v.is_closed, v.is_won, v.amount
    from v_conversation_insights v
    where v.kind = 'sales_call' and v.opportunity_id not in (select opportunity_id from ev)
)
select competitor,
       count(*) filter (where is_won)                         as won,
       count(*) filter (where is_closed and not is_won)       as lost,
       count(*) filter (where not is_closed)                  as open_deals,
       round(count(*) filter (where is_won)::numeric / nullif(count(*) filter (where is_closed), 0), 3) as win_rate,
       sum(amount) filter (where is_closed and not is_won)    as lost_amount,
       sum(amount) filter (where not is_closed)               as open_pipeline
from (select * from ev union all select * from no_comp) x
group by competitor;

-- Average customer sentiment by month, split by what later happened to the account.
create view v_sentiment_monthly as
select date_trunc('month', occurred_at)::date as month,
       case when kind = 'sales_call' then 'sales'
            when account_status = 'churned' then 'support: churned later'
            else 'support: still a customer' end as cohort,
       count(*) as conversations,
       round(avg(sentiment), 3) as avg_sentiment
from v_conversation_insights
group by 1, 2;

-- Accounts the conversations flag, with ARR, renewal and the Week 4 health band side by side.
create view v_churn_risk_accounts as
select distinct on (v.account_id)
    v.account_id, v.account_name, v.segment, v.account_status, v.arr, v.renewal_date, v.churn_date,
    v.churn_risk, v.insight ->> 'churn_risk_reason' as churn_risk_reason, v.confidence,
    v.insight -> 'risk_signals' as risk_signals,
    h.band as health_band, h.score as health_score,
    v.conversation_id, v.occurred_at
from v_conversation_insights v
left join v_account_health h on h.account_id = v.account_id
where v.kind <> 'sales_call'
order by v.account_id, v.occurred_at desc;

-- What the CRM says lost each deal vs what the call says. Same rule as taxonomy.effective_loss_driver:
-- a lost deal with a competitor under evaluation counts as lost to that competitor.
create view v_loss_reason_audit as
select conversation_id, opportunity_id, account_name, segment, amount, loss_reason as crm_loss_reason,
       case when insight ->> 'deal_outlook' = 'likely_loss' and exists (
                 select 1 from jsonb_array_elements(insight -> 'competitors_mentioned') c where c ->> 'context' = 'evaluating')
            then 'competitor' else insight ->> 'loss_driver' end as call_loss_driver,
       insight ->> 'loss_driver' as call_stated_reason,
       case loss_reason when 'Price' then 'price' when 'Missing Feature' then 'missing_feature'
                        when 'Lost to Competitor' then 'competitor' when 'No Decision / Status Quo' then 'no_decision'
                        when 'Timing / Budget' then 'timing_budget' when 'Champion Left' then 'champion_left' end as crm_driver
from v_conversation_insights
where kind = 'sales_call' and is_closed and not is_won;
