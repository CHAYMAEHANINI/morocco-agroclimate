select
    observation_date,
    year,
    month,
    mean_mm,
    max_mm,
    rainy_area_pct,
    is_rainy_day,
    sum(mean_mm) over (
        partition by year order by observation_date
    ) as cumulative_year_mm
from {{ ref('stg_chirps_daily') }}
