-- Singular test: a test is a query that returns the rows that are WRONG.
-- dbt passes the test when this returns zero rows.

select
    week_start,
    sport_type,
    count(*) as row_count
from {{ ref('weekly_training_summary') }}
group by week_start, sport_type
having count(*) > 1
