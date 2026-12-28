select
    `date` as observation_date,
    extract(year from `date`) as year,
    extract(month from `date`) as month,
    date_trunc(`date`, month) as month_start,
    mean_mm,
    median_mm,
    min_mm,
    max_mm,
    valid_pixels,
    rainy_pixels,
    round(100 * safe_divide(rainy_pixels, valid_pixels), 2) as rainy_area_pct,
    mean_mm >= {{ var('rainy_day_threshold_mm') }} as is_rainy_day,
    quality_status,
    source_uri,
    loaded_at
from {{ source('raw', 'chirps_daily_morocco') }}
