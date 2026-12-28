with annual as (

    select
        year,
        count(*) as days_count,
        sum(mean_mm) as total_mm,
        max(max_mm) as max_pixel_mm,
        countif(is_rainy_day) as rainy_days
    from {{ ref('stg_chirps_daily') }}
    group by year

)

select
    year,
    days_count,
    total_mm,
    max_pixel_mm,
    rainy_days,
    total_mm - lag(total_mm) over (order by year) as change_mm,
    round(
        100 * safe_divide(
            total_mm - lag(total_mm) over (order by year),
            lag(total_mm) over (order by year)
        ), 2
    ) as change_pct
from annual
