-- Q2. Do partner-sourced customers retain better than other sources?
-- Two views: every customer (source partly inferred from the first contact) and only customers with a won deal on
-- file (source known). Counts are shown so nobody reads a rate off a handful of accounts.
select scope, case when t.lead_source = 'Partner' then 'Partner' else 'All other' end as source,
       count(*) as customers, count(*) filter (where churn_arr < 0) as churned,
       round(1 - count(*) filter (where churn_arr < 0)::numeric / count(*), 3) as logo_retention,
       round(1 + sum(churn_arr) / sum(start_arr), 3) as grr,
       round(sum(end_arr) / sum(start_arr), 3)       as nrr
from v_retention_ttm_account t
cross join lateral (values ('all customers', true), ('won deal on file', t.source_basis = 'won deal')) s (scope, keep)
where keep and t.lead_source <> 'Unknown'
group by 1, 2
order by 1, 2 desc;
