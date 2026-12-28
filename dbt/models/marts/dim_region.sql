select distinct
    region_code,
    region_name
from {{ ref('stg_chirps_regions') }}
