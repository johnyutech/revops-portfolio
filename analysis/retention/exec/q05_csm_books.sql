-- Q5. Which CSM's book has the best and worst NRR, and is it explained by segment mix?
-- segments_in_book and csms_in_segment show whether CSM and segment can be told apart at all.
select t.csm, string_agg(distinct t.segment, ', ') as segment,
       count(distinct t.segment) as segments_in_book,
       (select count(distinct x.csm) from v_retention_ttm_account x where x.segment = min(t.segment)) as csms_in_segment,
       count(*) as customers, round(sum(start_arr)) as start_arr,
       round(1 + sum(churn_arr) / sum(start_arr), 3) as grr, round(sum(end_arr) / sum(start_arr), 3) as nrr
from v_retention_ttm_account t
group by t.csm
order by nrr desc;
