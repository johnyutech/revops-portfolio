-- Gross and net revenue retention by calendar quarter
--
-- Same definitions as 01, with the cohort reset at the start of each quarter. NOT annualized: four quarters
-- compound to roughly a year.
-- The denominator is ALL starting ARR. The dashboard's "renewal GRR" divides by ARR up for renewal that quarter,
-- so it reads lower. Both are valid; they answer different questions.
--
-- Partial periods: the data runs Dec 2024 to Nov 2026, so 2024-Q4 (1 month) and 2026-Q4 (2 months) are flagged
-- and shouldn't be compared with full quarters. No churn is possible in the data before Mar 6, 2025.
select quarter, is_partial, start_customers, churned_customers, start_arr, grr, nrr
from v_retention_quarterly
order by quarter_start;
