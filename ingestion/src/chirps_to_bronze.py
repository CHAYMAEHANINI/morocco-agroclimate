from pathlib import Path
from datetime import date, timedelta, datetime, timezone
import argparse
import csv
import hashlib
import os
import time

from dotenv import load_dotenv
import requests
import rasterio
from google.cloud import storage
from google.api_core.exceptions import PreconditionFailed


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENV_FILE = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=ENV_FILE)

REQUIRED_VARIABLES = [
    "GCP_PROJECT_ID",
    "GCS_BUCKET_NAME",
    "GCP_REGION",
    "CHIRPS_VERSION",
    "CHIRPS_PRODUCT",
    "CHIRPS_BASE_URL",
]

missing_variables = [
    name for name in REQUIRED_VARIABLES
    if not os.getenv(name)
]

if missing_variables:
    raise ValueError(
        f"Missing environment variables: {missing_variables}"
    )

PROJECT_ID = os.getenv("GCP_PROJECT_ID")
BUCKET_NAME = os.getenv("GCS_BUCKET_NAME")
GCP_REGION = os.getenv("GCP_REGION")

PRODUCT_VERSION = os.getenv("CHIRPS_VERSION")
PRODUCT_NAME = os.getenv("CHIRPS_PRODUCT")
BASE_URL = os.getenv("CHIRPS_BASE_URL").rstrip("/")

BRONZE_DIR = (
    PROJECT_ROOT
    / "data"
    / "local"
    / "bronze"
    / "chirps"
)

MAX_DOWNLOAD_ATTEMPTS = 3

# Manifest configuration
MANIFEST_FILE = BRONZE_DIR / "manifest.csv"

MANIFEST_COLUMNS = [
    "date",
    "status",
    "file_size_bytes",
    "sha256",
    "gcs_uri",
    "ingested_at_utc",
    "error_message",
]


# ============================================================
# 2. BUILD PATHS FOR ONE DATE
# ============================================================

def build_paths(data_date: date) -> dict:
    """Build source URL, local path and GCS object."""

    file_name = (
        f"chirps-v{PRODUCT_VERSION}.{PRODUCT_NAME}."
        f"{data_date:%Y.%m.%d}.tif"
    )

    source_url = (
        f"{BASE_URL}/{data_date:%Y}/{file_name}"
    )

    local_file = BRONZE_DIR / file_name

    gcs_object = (
        f"bronze/chirps/version={PRODUCT_VERSION}/"
        f"product={PRODUCT_NAME}/"
        f"year={data_date:%Y}/"
        f"month={data_date:%m}/"
        f"day={data_date:%d}/"
        f"{file_name}"
    )

    return {
        "file_name": file_name,
        "source_url": source_url,
        "local_file": local_file,
        "gcs_object": gcs_object,
    }


# ============================================================
# 3. CHECKSUM
# ============================================================

def calculate_sha256(file_path: Path) -> str:
    """Calculate SHA-256 fingerprint of a file."""

    sha256 = hashlib.sha256()

    with file_path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            sha256.update(chunk)

    return sha256.hexdigest()


# ============================================================
# 4. INGESTION MANIFEST
# ============================================================

def create_manifest_record(
    data_date: date,
    status: str,
    error_message: str = "",
) -> dict:
    """Build one manifest record for an ingestion date."""

    paths = build_paths(data_date)
    local_file = paths["local_file"]

    file_size = ""
    checksum = ""

    if local_file.exists():

        file_size = local_file.stat().st_size

        try:
            checksum = calculate_sha256(local_file)

        except OSError:
            checksum = ""

    return {
        "date": data_date.isoformat(),
        "status": status,
        "file_size_bytes": file_size,
        "sha256": checksum,
        "gcs_uri": (
            f"gs://{BUCKET_NAME}/{paths['gcs_object']}"
        ),
        "ingested_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "error_message": error_message,
    }


def update_manifest(record: dict) -> None:
    """
    Insert or update a date in the CSV manifest.

    Each date is stored only once.
    Reprocessing the same date updates its record.
    """

    BRONZE_DIR.mkdir(parents=True, exist_ok=True)

    records_by_date = {}

    # Read existing manifest.
    if MANIFEST_FILE.exists():

        with MANIFEST_FILE.open(
            "r",
            newline="",
            encoding="utf-8",
        ) as file:

            reader = csv.DictReader(file)

            for existing_record in reader:

                existing_date = existing_record.get("date")

                if existing_date:
                    records_by_date[existing_date] = (
                        existing_record
                    )

    # Insert or update current date.
    records_by_date[record["date"]] = record

    # Write a temporary CSV first.
    temporary_manifest = MANIFEST_FILE.with_suffix(
        ".tmp"
    )

    with temporary_manifest.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=MANIFEST_COLUMNS,
        )

        writer.writeheader()

        for record_date in sorted(records_by_date):

            writer.writerow(
                records_by_date[record_date]
            )

    # Replace previous manifest.
    os.replace(
        temporary_manifest,
        MANIFEST_FILE,
    )

    print("Manifest updated:", MANIFEST_FILE)


# ============================================================
# 5. DOWNLOAD ONE CHIRPS FILE
# ============================================================

def download_chirps(
    data_date: date,
    source_url: str,
    local_file: Path,
) -> Path:
    """Download one daily CHIRPS GeoTIFF with retries."""

    BRONZE_DIR.mkdir(parents=True, exist_ok=True)

    temporary_file = local_file.with_name(
        local_file.stem + ".part.tif"
    )

    print("Downloading:", data_date)
    print("Source:", source_url)

    for attempt in range(1, MAX_DOWNLOAD_ATTEMPTS + 1):

        try:

            with requests.get(
                source_url,
                stream=True,
                timeout=(30, 180),
            ) as response:

                response.raise_for_status()

                with temporary_file.open("wb") as file:

                    for chunk in response.iter_content(
                        chunk_size=1024 * 1024
                    ):

                        if chunk:
                            file.write(chunk)

            if not temporary_file.exists():
                raise RuntimeError(
                    "Downloaded file was not created."
                )

            if temporary_file.stat().st_size == 0:
                raise RuntimeError(
                    "Downloaded file is empty."
                )

            print(
                "Download successful:",
                f"{temporary_file.stat().st_size:,} bytes",
            )

            return temporary_file

        except requests.exceptions.HTTPError as error:

            temporary_file.unlink(missing_ok=True)

            status_code = (
                error.response.status_code
                if error.response is not None
                else None
            )

            # Retry only for rate limits and server errors.
            if status_code != 429 and (
                status_code is None or status_code < 500
            ):
                raise

            if attempt == MAX_DOWNLOAD_ATTEMPTS:
                raise

            print(
                f"Temporary HTTP error. "
                f"Retry {attempt}/{MAX_DOWNLOAD_ATTEMPTS}"
            )

        except (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError,
        ):

            temporary_file.unlink(missing_ok=True)

            if attempt == MAX_DOWNLOAD_ATTEMPTS:
                raise

            print(
                f"Network error. "
                f"Retry {attempt}/{MAX_DOWNLOAD_ATTEMPTS}"
            )

        time.sleep(2 ** attempt)

    raise RuntimeError("Download failed after retries.")


# ============================================================
# 6. VALIDATE GEOTIFF
# ============================================================

def validate_raster(file_path: Path) -> dict:
    """Validate the basic structure of a CHIRPS GeoTIFF."""

    with rasterio.open(file_path) as dataset:

        metadata = {
            "driver": dataset.driver,
            "width": dataset.width,
            "height": dataset.height,
            "bands": dataset.count,
            "crs": str(dataset.crs),
            "nodata": dataset.nodata,
            "dtype": dataset.dtypes[0],
            "bounds": str(dataset.bounds),
        }

        if dataset.driver != "GTiff":
            raise ValueError("Unexpected raster format.")

        if dataset.count != 1:
            raise ValueError(
                "Expected exactly one raster band."
            )

        if dataset.width <= 0 or dataset.height <= 0:
            raise ValueError("Invalid raster dimensions.")

        if (
            dataset.crs is None
            or dataset.crs.to_epsg() != 4326
        ):
            raise ValueError("Expected CRS EPSG:4326.")

        # Read every pixel: a truncated file can have a valid header.
        dataset.read(1)

    return metadata


# ============================================================
# 7. SAVE LOCAL BRONZE
# ============================================================

def save_local_bronze(
    temporary_file: Path,
    local_file: Path,
    checksum: str,
) -> None:
    """Save original file without overwriting different data."""

    if local_file.exists():

        existing_checksum = calculate_sha256(local_file)

        if existing_checksum != checksum:
            raise RuntimeError(
                "Different local file already exists. "
                "Existing file was preserved."
            )

        print("Identical local file already exists. Skipping.")
        temporary_file.unlink(missing_ok=True)
        return

    os.replace(temporary_file, local_file)

    print("Local Bronze saved:", local_file)


# ============================================================
# 8. UPLOAD TO GOOGLE CLOUD STORAGE
# ============================================================

def verify_blob(blob, local_file: Path, checksum: str) -> None:
    """Check the stored object's size and SHA-256 metadata."""

    blob.reload()

    expected_size = local_file.stat().st_size

    if blob.size != expected_size:
        raise RuntimeError(
            f"GCS size mismatch: {blob.size} != {expected_size}."
        )

    if (blob.metadata or {}).get("sha256") != checksum:
        raise RuntimeError(
            "Different GCS object already exists or checksum "
            "metadata does not match. Object was preserved."
        )


def upload_to_gcs(
    client: storage.Client,
    data_date: date,
    local_file: Path,
    gcs_object: str,
    checksum: str,
) -> None:
    """Upload one file to GCS without overwriting existing data."""

    bucket = client.bucket(BUCKET_NAME)
    blob = bucket.blob(gcs_object)

    if blob.exists(client=client):

        verify_blob(blob, local_file, checksum)
        print("Identical GCS object already exists. Skipping.")
        return

    blob.metadata = {
        "source": "CHIRPS",
        "product": PRODUCT_NAME,
        "version": PRODUCT_VERSION,
        "data_date": data_date.isoformat(),
        "sha256": checksum,
        "layer": "bronze",
    }

    try:

        blob.upload_from_filename(
            str(local_file),
            content_type="image/tiff",
            checksum="auto",
            if_generation_match=0,
        )

    except PreconditionFailed:

        # Another process may have created this object.
        print("GCS object was created concurrently. Verifying.")

    verify_blob(blob, local_file, checksum)

    print("GCS upload verified.")
    print(f"gs://{BUCKET_NAME}/{gcs_object}")


# ============================================================
# 9. PROCESS ONE DATE
# ============================================================

def process_date(
    data_date: date,
    client: storage.Client,
) -> None:
    """Run the complete ingestion process for one date."""

    paths = build_paths(data_date)

    local_file = paths["local_file"]
    temporary_file = None

    print("\n" + "=" * 65)
    print("PROCESSING DATE:", data_date)
    print("=" * 65)

    try:

        # Reuse local file if it already exists.
        if local_file.exists():

            print("Local file already exists. Checking it.")

            validate_raster(local_file)
            checksum = calculate_sha256(local_file)

        else:

            # Download
            temporary_file = download_chirps(
                data_date,
                paths["source_url"],
                local_file,
            )

            # Validate
            print("Validating GeoTIFF...")

            metadata = validate_raster(temporary_file)

            print("Raster validation successful.")

            for key, value in metadata.items():
                print(f"{key}: {value}")

            # Checksum
            checksum = calculate_sha256(temporary_file)

            # Save local Bronze
            save_local_bronze(
                temporary_file,
                local_file,
                checksum,
            )

            temporary_file = None

        print("SHA-256:", checksum)

        # Upload or verify existing GCS object.
        upload_to_gcs(
            client,
            data_date,
            local_file,
            paths["gcs_object"],
            checksum,
        )

        print("DATE COMPLETED SUCCESSFULLY:", data_date)

    finally:

        if temporary_file is not None:
            temporary_file.unlink(missing_ok=True)


# ============================================================
# 10. GENERATE DATE RANGE
# ============================================================

def generate_dates(
    start_date: date,
    end_date: date,
) -> list[date]:
    """Generate dates using an exclusive end date."""

    if end_date <= start_date:
        raise ValueError(
            "End date must be later than start date."
        )

    dates = []
    current = start_date

    while current < end_date:

        dates.append(current)
        current += timedelta(days=1)

    return dates


# ============================================================
# 11. BATCH RUNNER WITH MANIFEST
# ============================================================

def run_batch(
    start_date: date,
    end_date: date,
    dry_run: bool = False,
) -> int:
    """Process every date and persist results in the manifest."""

    dates = generate_dates(start_date, end_date)

    print("\n" + "=" * 65)
    print("MOROCCO AGROCLIMATE - CHIRPS BATCH")
    print("=" * 65)

    print("Start date:", start_date)
    print("End date (exclusive):", end_date)
    print("Total dates:", len(dates))

    if dry_run:

        print("\nDRY RUN - NO DOWNLOADS OR GCS UPLOADS")

        print("First dates:", dates[:5])
        print("Last dates:", dates[-5:])
        print(
            "Leap day included:",
            date(2024, 2, 29) in dates,
        )

        print("\nDry run completed successfully.")
        return 0

    client = storage.Client(project=PROJECT_ID)

    successful = []
    failed = []

    for index, data_date in enumerate(dates, start=1):

        print(f"\nBATCH PROGRESS: {index}/{len(dates)}")

        try:

            process_date(data_date, client)

            record = create_manifest_record(
                data_date=data_date,
                status="SUCCESS",
            )

            update_manifest(record)

            build_paths(data_date)["local_file"].unlink(missing_ok=True)

            successful.append(data_date)

        except Exception as error:

            error_message = str(error)

            failed.append({
                "date": data_date,
                "error": error_message,
            })

            print("DATE FAILED:", data_date)
            print("Error:", error_message)

            # Save failed date in manifest.
            try:

                record = create_manifest_record(
                    data_date=data_date,
                    status="FAILED",
                    error_message=error_message,
                )

                update_manifest(record)

            except Exception as manifest_error:

                print(
                    "WARNING: Could not update manifest:",
                    manifest_error,
                )

            print("Continuing with the next date.")

    # Final report
    print("\n" + "=" * 65)
    print("BATCH INGESTION REPORT")
    print("=" * 65)

    print("Total dates:", len(dates))
    print("Successful:", len(successful))
    print("Failed:", len(failed))

    print("Manifest:", MANIFEST_FILE)

    if failed:

        print("\nFAILED DATES:")

        for item in failed:
            print(item["date"], "->", item["error"])

    print("\nBATCH COMPLETED.")

    return 1 if failed else 0


# ============================================================
# 12. COMMAND LINE INTERFACE
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="CHIRPS daily and batch ingestion"
    )

    parser.add_argument(
        "--start-date",
        help="Batch start date: YYYY-MM-DD",
    )

    parser.add_argument(
        "--end-date",
        help="Batch end date (exclusive): YYYY-MM-DD",
    )

    parser.add_argument(
        "--date",
        help="Process one date: YYYY-MM-DD",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate and inspect dates without downloading",
    )

    args = parser.parse_args()

    # Batch mode
    if args.start_date or args.end_date:

        if not args.start_date or not args.end_date:
            parser.error(
                "Batch mode requires both --start-date and --end-date."
            )

        if args.date:
            parser.error(
                "Use either --date or a date range, not both."
            )

        try:

            start_date = date.fromisoformat(args.start_date)
            end_date = date.fromisoformat(args.end_date)

        except ValueError:

            parser.error(
                "Dates must use YYYY-MM-DD format."
            )

        exit_code = run_batch(
            start_date,
            end_date,
            dry_run=args.dry_run,
        )

        raise SystemExit(exit_code)

    # Single-date mode
    if args.date:

        try:
            data_date = date.fromisoformat(args.date)

        except ValueError:

            parser.error(
                "--date must use YYYY-MM-DD format."
            )

    else:

        # Backward compatibility with old .env setting.
        configured_date = os.getenv("CHIRPS_DATA_DATE")

        if not configured_date:

            parser.error(
                "Provide --date or both --start-date and --end-date."
            )

        try:
            data_date = date.fromisoformat(configured_date)

        except ValueError:

            parser.error(
                "CHIRPS_DATA_DATE must use YYYY-MM-DD format."
            )

    if args.dry_run:

        print("Single date:", data_date)
        print("Paths:", build_paths(data_date))
        print("Dry run completed. No data downloaded.")
        return

    client = storage.Client(project=PROJECT_ID)

    try:

        process_date(data_date, client)

        record = create_manifest_record(
            data_date=data_date,
            status="SUCCESS",
        )

        update_manifest(record)

        build_paths(data_date)["local_file"].unlink(missing_ok=True)

    except Exception as error:

        print("SINGLE DATE FAILED:", error)

        try:

            record = create_manifest_record(
                data_date=data_date,
                status="FAILED",
                error_message=str(error),
            )

            update_manifest(record)

        except Exception as manifest_error:

            print(
                "WARNING: Could not update manifest:",
                manifest_error,
            )

        raise


if __name__ == "__main__":
    main()