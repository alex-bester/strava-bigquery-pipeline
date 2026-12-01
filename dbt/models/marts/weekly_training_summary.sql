-- Gold / mart model: one row per ISO week (Monday start) per sport.
-- This is the table a Looker Studio dashboard reads.

with activities as (

    select * from {{ ref('stg_strava__activities') }}

)

select
    date_trunc(date(start_time_sast), isoweek)  as week_start,
    sport_type,
    count(*)                                    as activity_count,
    round(sum(distance_km), 2)                  as total_distance_km,
    round(sum(moving_minutes) / 60, 2)          as total_moving_hours,
    round(sum(elevation_gain_m), 0)             as total_elevation_gain_m,
    round(avg(avg_heartrate), 1)                as avg_heartrate
from activities
group by week_start, sport_type
