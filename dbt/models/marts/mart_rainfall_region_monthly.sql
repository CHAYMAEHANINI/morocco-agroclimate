select
    region_code,
    region_name,
    month_start,
    year,
    month,
    count(*) as days_count,
    sum(mean_mm) as total_mm,
    max(max_mm) as max_pixel_mm,
    countif(is_rainy_day) as rainy_days
from {{ ref('stg_chirps_regions') }}
group by region_code, region_name, month_start, year, month
