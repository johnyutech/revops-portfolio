-- Logo retention vs dollar retention, trailing 12 months
--
-- Logo retention   = customers kept / customers at the start. Every customer counts the same.
-- Dollar retention = GRR (see 01). Every dollar counts the same.
-- Dollar above logo means the customers lost were smaller than average, and the reverse.
-- logo_low / logo_high: 95% Wilson interval. Where segments overlap, the ranking is directional only.
with r as (
    select *, logo_retention::numeric as p, start_customers::numeric as n, 1.96::numeric as z
    from v_retention_ttm
    where dimension in ('All', 'Segment')
)
select value as segment, start_customers, churned_customers, logo_retention, grr as dollar_retention,
       round(((p + z*z/(2*n) - z * sqrt(p*(1-p)/n + z*z/(4*n*n))) / (1 + z*z/n))::numeric, 3) as logo_low,
       round(((p + z*z/(2*n) + z * sqrt(p*(1-p)/n + z*z/(4*n*n))) / (1 + z*z/n))::numeric, 3) as logo_high,
       round(-churn_arr / churned_customers)                                                  as avg_churned_arr,
       round(start_arr / start_customers)                                                     as avg_start_arr
from r
order by dimension, start_arr desc;
