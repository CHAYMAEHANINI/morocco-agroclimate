-- The pixel-weighted mean of the regions must equal the national mean.
with regions as (

    select
        observation_date,
        sum(valid_pixels) as valid_pixels,
        safe_divide(
            sum(mean_mm * valid_pixels), sum(valid_pixels)
        ) as mean_mm
    from {{ ref('stg_chirps_regions') }}
    group by observation_date

)

select n.observation_date
from {{ ref('stg_chirps_daily') }} as n
left join regions as r on r.observation_date = n.observation_date
where r.observation_date is null
   or r.valid_pixels != n.valid_pixels
   or abs(r.mean_mm - n.mean_mm) > 0.001
