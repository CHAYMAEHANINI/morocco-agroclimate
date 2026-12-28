-- Fails on a missing or duplicated region for any day.
select observation_date
from {{ ref('stg_chirps_regions') }}
group by observation_date
having count(*) != 12 or count(distinct region_code) != 12
