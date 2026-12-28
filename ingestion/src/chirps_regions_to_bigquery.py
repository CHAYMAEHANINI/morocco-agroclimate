"""Load daily rainfall statistics for each Moroccan region into BigQuery."""

from datetime import date, datetime, timezone
import argparse
import json
import os
import time

from google.cloud import bigquery
import numpy as np
import rasterio
from rasterio.features import geometry_mask

from ingestion.src.chirps_to_bronze import generate_dates
from ingestion.src.chirps_quality_audit import (
    MISSING_SENTINEL,
    PROJECT_ROOT,
    raster_file,
)
from ingestion.src.chirps_to_bigquery import (
    CHUNK_SIZE,
    ensure_table,
    loaded_dates,
    save_rows,
)

TABLE_NAME = "raw.chirps_daily_regions"
REGIONS_FILE = (
    PROJECT_ROOT / "data" / "reference" / "boundaries" / "morocco_adm1.geojson"
)
EXPECTED_REGIONS = 12
MAX_ATTEMPTS = 3

SCHEMA = [
    bigquery.SchemaField("date", "DATE", mode="REQUIRED"),
    bigquery.SchemaField("region_code", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("region_name", "STRING"),
    bigquery.SchemaField("mean_mm", "FLOAT"),
    bigquery.SchemaField("max_mm", "FLOAT"),
    bigquery.SchemaField("valid_pixels", "INTEGER"),
    bigquery.SchemaField("rainy_pixels", "INTEGER"),
    bigquery.SchemaField("total_pixels", "INTEGER"),
    bigquery.SchemaField("loaded_at", "TIMESTAMP"),
]


def load_regions() -> list:

    with REGIONS_FILE.open("r", encoding="utf-8") as file:
        features = json.load(file)["features"]

    if len(features) != EXPECTED_REGIONS:
        raise ValueError(f"Expected 12 regions, found {len(features)}.")

    return [
        (
            feature["properties"]["shapeISO"],
            feature["properties"]["shapeName"],
            feature["geometry"],
        )
        for feature in features
    ]


def region_rows(data_date: date, raster_path, regions: list) -> list:
    """Compute one row per region from one raster."""

    with rasterio.open(raster_path) as dataset:
        values = dataset.read(1)
        readable = dataset.read_masks(1) != 0
        transform = dataset.transform

    valid = (
        readable
        & np.isfinite(values)
        & (values != MISSING_SENTINEL)
        & (values >= 0)
    )
    loaded_at = datetime.now(timezone.utc).isoformat()
    rows = []

    for code, name, geometry in regions:

        inside = geometry_mask(
            [geometry],
            out_shape=values.shape,
            transform=transform,
            invert=True,
        )
        data = values[inside & valid]

        rows.append({
            "date": data_date.isoformat(),
            "region_code": code,
            "region_name": name,
            "mean_mm": float(data.mean(dtype="float64")) if data.size else None,
            "max_mm": float(data.max()) if data.size else None,
            "valid_pixels": int(data.size),
            "rainy_pixels": int(np.count_nonzero(data > 0)),
            "total_pixels": int(np.count_nonzero(inside)),
            "loaded_at": loaded_at,
        })

    return rows


def process_date(data_date: date, regions: list) -> list:
    """Retry a date when the download is interrupted."""

    for attempt in range(1, MAX_ATTEMPTS + 1):

        try:
            with raster_file(data_date) as raster_path:
                return region_rows(data_date, raster_path, regions)

        except Exception as error:

            if attempt == MAX_ATTEMPTS:
                raise

            print(f"Retry {attempt}/{MAX_ATTEMPTS} {data_date}: {error}")
            time.sleep(10 * attempt)


def run(start_date: date, end_date: date, force: bool = False) -> int:

    project = os.getenv("GCP_PROJECT_ID")
    target = f"{project}.{TABLE_NAME}"
    client = bigquery.Client(
        project=project, location=os.getenv("GCP_REGION")
    )

    ensure_table(client, target, SCHEMA)

    dates = generate_dates(start_date, end_date)

    if not force:
        done = loaded_dates(client, target)
        dates = [day for day in dates if day not in done]

    print("Dates to process:", len(dates))

    regions = load_regions()
    rows = []
    failed = []

    for index, data_date in enumerate(dates, start=1):

        try:
            rows.extend(process_date(data_date, regions))
            print(f"{index}/{len(dates)} {data_date} OK")

        except Exception as error:
            failed.append(data_date)
            print(f"{index}/{len(dates)} {data_date} FAILED: {error}")

        full = len(rows) >= CHUNK_SIZE * EXPECTED_REGIONS

        if rows and (full or index == len(dates)):
            save_rows(
                client, target, rows, SCHEMA, keys=("date", "region_code")
            )
            rows = []

    print("Failed dates:", [day.isoformat() for day in failed])

    return 1 if failed else 0


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", required=True, type=date.fromisoformat)
    parser.add_argument(
        "--end-date", required=True, type=date.fromisoformat, help="Exclusive"
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    raise SystemExit(run(args.start_date, args.end_date, args.force))


if __name__ == "__main__":
    main()
