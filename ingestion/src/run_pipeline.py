"""Run the whole pipeline for the dates that are not loaded yet.

Without arguments: start at the first missing date and stop at the last
file published by CHIRPS. With both dates: process that range.
"""

from datetime import date, timedelta
import argparse
import os
import subprocess

from google.cloud import bigquery
import requests

from ingestion.src import chirps_regions_to_bigquery as regions
from ingestion.src import chirps_to_bigquery as national
from ingestion.src.chirps_to_bronze import PROJECT_ROOT, build_paths, run_batch

DEFAULT_START = date(2024, 1, 1)


def is_published(data_date: date) -> bool:

    response = requests.head(
        build_paths(data_date)["source_url"],
        timeout=60,
        allow_redirects=True,
    )

    if response.status_code == 404:
        return False

    # Any other error must fail the run, not look like "no new data".
    response.raise_for_status()

    return True


def first_missing(start: date, loaded: set) -> date:

    while start in loaded:
        start += timedelta(days=1)

    return start


def published_end(start: date, today: date) -> date:
    """Return the exclusive end of the published dates."""

    end = start

    while end < today and is_published(end):
        end += timedelta(days=1)

    return end


def loaded_in_both() -> set:

    project = os.getenv("GCP_PROJECT_ID")
    client = bigquery.Client(
        project=project, location=os.getenv("GCP_REGION")
    )
    daily = f"{project}.{national.TABLE_NAME}"
    regional = f"{project}.{regions.TABLE_NAME}"

    national.ensure_table(client, daily)
    national.ensure_table(client, regional, regions.SCHEMA)

    return (
        national.loaded_dates(client, daily)
        & national.loaded_dates(client, regional)
    )


def run_dbt() -> int:

    folder = str(PROJECT_ROOT / "dbt")

    return subprocess.run(
        ["dbt", "build", "--project-dir", folder, "--profiles-dir", folder],
        check=False,
    ).returncode


def run(start: date | None = None, end: date | None = None) -> int:

    if start is None:
        start = first_missing(DEFAULT_START, loaded_in_both())
        end = published_end(start, date.today())

    if end <= start:
        print("No new data published since", start)
        return 0

    print("Processing", start, "to", end, "(excluded)")

    # Stop at the first failing step: the next run resumes from there.
    for step in (run_batch, national.run, regions.run):
        if step(start, end) != 0:
            return 1

    return run_dbt()


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", type=date.fromisoformat)
    parser.add_argument(
        "--end-date", type=date.fromisoformat, help="Exclusive"
    )
    args = parser.parse_args()

    if (args.start_date is None) != (args.end_date is None):
        parser.error("Give both --start-date and --end-date, or neither.")

    raise SystemExit(run(args.start_date, args.end_date))


if __name__ == "__main__":
    main()
