select
    month_start,
    year,
    month,
    count(*) as days_count,
    sum(mean_mm) as total_mm,
    avg(mean_mm) as avg_daily_mm,
    max(max_mm) as max_pixel_mm,
    countif(is_rainy_day) as rainy_days,
    avg(rainy_area_pct) as avg_rainy_area_pct
from {{ ref('stg_chirps_daily') }}
group by month_start, year, month
