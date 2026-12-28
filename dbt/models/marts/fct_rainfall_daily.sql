-- Grain: one row per day and region.
select
    observation_date as date_day,
    region_code,
    mean_mm,
    max_mm,
    valid_pixels,
    rainy_pixels,
    -- Additive: divide by valid_pixels to get a mean over several regions.
    mean_mm * valid_pixels as rain_pixel_sum_mm
from {{ ref('stg_chirps_regions') }}
