-- Fails on negative rainfall or a mean outside the min-max range.
select *
from {{ ref('stg_chirps_daily') }}
where min_mm < 0
   or mean_mm < min_mm
   or mean_mm > max_mm
   or rainy_pixels > valid_pixels
