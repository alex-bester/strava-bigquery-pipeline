-- Staging model: one row per activity, JSON unpacked into typed, renamed columns.
-- Rule of thumb: staging models only rename, cast and clean. No joins, no aggregations.

with source as (

    select * from {{ source('strava', 'activities') }}

),

parsed as (

    select
        activity_id,
        ingested_at,

        json_value(raw_payload, '$.name')                                          as activity_name,
        json_value(raw_payload, '$.sport_type')                                    as sport_type,

        safe_cast(json_value(raw_payload, '$.distance') as float64) / 1000         as distance_km,
        safe_cast(json_value(raw_payload, '$.moving_time') as int64) / 60          as moving_minutes,
        safe_cast(json_value(raw_payload, '$.elapsed_time') as int64) / 60         as elapsed_minutes,
        safe_cast(json_value(raw_payload, '$.total_elevation_gain') as float64)    as elevation_gain_m,
        safe_cast(json_value(raw_payload, '$.average_heartrate') as float64)       as avg_heartrate,
        safe_cast(json_value(raw_payload, '$.max_heartrate') as float64)           as max_heartrate,
        safe_cast(json_value(raw_payload, '$.average_watts') as float64)           as avg_watts,

        safe_cast(json_value(raw_payload, '$.start_date') as timestamp)            as start_time_utc

    from source

)

select
    *,
    datetime(start_time_utc, 'Africa/Johannesburg') as start_time_sast
from parsed
