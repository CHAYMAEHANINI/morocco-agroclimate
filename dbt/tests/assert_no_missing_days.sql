-- Fails when a day is missing between the first and last observation.
select
    count(*) as row_count,
    date_diff(max(observation_date), min(observation_date), day) + 1 as expected
from {{ ref('stg_chirps_daily') }}
having count(*) != date_diff(max(observation_date), min(observation_date), day) + 1
