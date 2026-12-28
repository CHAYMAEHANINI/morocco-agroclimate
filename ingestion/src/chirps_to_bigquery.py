"""Audit CHIRPS rasters and load daily Morocco statistics into BigQuery."""

from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from io import StringIO
import argparse
import os
import uuid

from google.cloud import bigquery

# Importing these modules also loads the .env file.
from ingestion.src.chirps_to_bronze import build_paths, generate_dates
from ingestion.src.chirps_quality_audit import (
    audit_raster,
    load_morocco_geometry,
)

TABLE_NAME = "raw.chirps_daily_morocco"

# Rows are saved every CHUNK_SIZE dates, so a stopped run keeps its work.
CHUNK_SIZE = 30

SCHEMA = [
    bigquery.SchemaField("date", "DATE", mode="REQUIRED"),
    bigquery.SchemaField("mean_mm", "FLOAT"),
    bigquery.SchemaField("median_mm", "FLOAT"),
    bigquery.SchemaField("min_mm", "FLOAT"),
    bigquery.SchemaField("max_mm", "FLOAT"),
    bigquery.SchemaField("valid_pixels", "INTEGER"),
    bigquery.SchemaField("rainy_pixels", "INTEGER"),
    bigquery.SchemaField("quality_status", "STRING"),
    bigquery.SchemaField("source_uri", "STRING"),
    bigquery.SchemaField("loaded_at", "TIMESTAMP"),
]


def build_row(data_date: date, audit: dict, bucket: str) -> dict:
    """Turn one audit result into one table row."""

    def number(key):
        return None if audit[key] == "" else audit[key]

    return {
        "date": data_date.isoformat(),
        "mean_mm": number("morocco_mean_mm"),
        "median_mm": number("morocco_median_mm"),
        "min_mm": number("morocco_minimum_mm"),
        "max_mm": number("morocco_maximum_mm"),
        "valid_pixels": audit["morocco_valid_pixels"],
        "rainy_pixels": audit["morocco_positive_pixels"],
        "quality_status": audit["quality_status"],
        "source_uri": f"gs://{bucket}/{build_paths(data_date)['gcs_object']}",
        "loaded_at": datetime.now(timezone.utc).isoformat(),
    }


def merge_sql(
    target: str, temporary: str, schema=SCHEMA, keys=("date",)
) -> str:
    """Update existing rows and insert new ones: never duplicate."""

    columns = [field.name for field in schema]
    matches = " AND ".join(f"T.`{key}` = S.`{key}`" for key in keys)
    updates = ", ".join(
        f"T.`{name}` = S.`{name}`" for name in columns if name not in keys
    )
    names = ", ".join(f"`{name}`" for name in columns)
    values = ", ".join(f"S.`{name}`" for name in columns)

    return (
        f"MERGE `{target}` T USING `{temporary}` S "
        f"ON {matches} "
        f"WHEN MATCHED THEN UPDATE SET {updates} "
        f"WHEN NOT MATCHED THEN INSERT ({names}) VALUES ({values})"
    )


def ensure_table(
    client: bigquery.Client, target: str, schema=SCHEMA
) -> None:

    table = bigquery.Table(target, schema=schema)
    table.time_partitioning = bigquery.TimePartitioning(
        type_=bigquery.TimePartitioningType.MONTH,
        field="date",
    )
    client.create_table(table, exists_ok=True)


def loaded_dates(client: bigquery.Client, target: str) -> set:

    rows = client.query(f"SELECT `date` FROM `{target}`").result()

    return {row["date"] for row in rows}


def save_rows(
    client: bigquery.Client,
    target: str,
    rows: list,
    schema=SCHEMA,
    keys=("date",),
) -> None:
    """Load rows into a temporary table, then merge them."""

    temporary = f"{target}_tmp_{uuid.uuid4().hex[:8]}"

    try:

        client.load_table_from_json(
            rows,
            temporary,
            job_config=bigquery.LoadJobConfig(schema=schema),
        ).result()

        client.query(
            merge_sql(target, temporary, schema, keys)
        ).result()

    finally:

        client.delete_table(temporary, not_found_ok=True)

    print(f"Saved {len(rows)} rows to {target}")


def run(start_date: date, end_date: date, force: bool = False) -> int:

    project = os.getenv("GCP_PROJECT_ID")
    bucket = os.getenv("GCS_BUCKET_NAME")
    target = f"{project}.{TABLE_NAME}"

    client = bigquery.Client(
        project=project,
        location=os.getenv("GCP_REGION"),
    )

    ensure_table(client, target)

    dates = generate_dates(start_date, end_date)

    if not force:
        done = loaded_dates(client, target)
        dates = [day for day in dates if day not in done]

    print("Dates to process:", len(dates))

    geometry = load_morocco_geometry()
    rows = []
    failed = []

    for index, data_date in enumerate(dates, start=1):

        try:
            # The audit prints every metric: keep the output short.
            with redirect_stdout(StringIO()):
                audit = audit_raster(data_date, geometry)

            rows.append(build_row(data_date, audit, bucket))
            print(
                f"{index}/{len(dates)} {data_date} "
                f"{audit['quality_status']}"
            )

        except Exception as error:
            failed.append(data_date)
            print(f"{index}/{len(dates)} {data_date} FAILED: {error}")

        if rows and (len(rows) == CHUNK_SIZE or index == len(dates)):
            save_rows(client, target, rows)
            rows = []

    print("Failed dates:", [day.isoformat() for day in failed])

    return 1 if failed else 0


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start-date", required=True, type=date.fromisoformat
    )
    parser.add_argument(
        "--end-date", required=True, type=date.fromisoformat,
        help="Exclusive",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Recompute dates that are already in the table",
    )
    args = parser.parse_args()

    raise SystemExit(run(args.start_date, args.end_date, args.force))


if __name__ == "__main__":
    main()
