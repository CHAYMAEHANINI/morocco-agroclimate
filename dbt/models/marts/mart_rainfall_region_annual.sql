with annual as (

    select
        region_code,
        region_name,
        year,
        count(*) as days_count,
        sum(mean_mm) as total_mm,
        max(max_mm) as max_pixel_mm,
        countif(is_rainy_day) as rainy_days
    from {{ ref('stg_chirps_regions') }}
    group by region_code, region_name, year

)

select
    region_code,
    region_name,
    year,
    days_count,
    total_mm,
    max_pixel_mm,
    rainy_days,
    total_mm - lag(total_mm) over (
        partition by region_code order by year
    ) as change_mm,
    round(
        100 * safe_divide(
            total_mm - lag(total_mm) over (
                partition by region_code order by year
            ),
            lag(total_mm) over (partition by region_code order by year)
        ), 2
    ) as change_pct
from annual
