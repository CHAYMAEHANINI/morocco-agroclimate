
from pathlib import Path
from datetime import date, timedelta
import argparse
import csv
import os

import numpy as np
import rasterio
from dotenv import load_dotenv


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

PRODUCT_VERSION = os.getenv("CHIRPS_VERSION")
PRODUCT_NAME = os.getenv("CHIRPS_PRODUCT")

BRONZE_DIR = (
    PROJECT_ROOT
    / "data"
    / "local"
    / "bronze"
    / "chirps"
)

SILVER_DIR = (
    PROJECT_ROOT
    / "data"
    / "local"
    / "silver"
    / "chirps"
)

AUDIT_FILE = SILVER_DIR / "quality_audit.csv"

MISSING_SENTINEL = -9999


# ============================================================
# 2. BUILD FILE PATH
# ============================================================

def get_raster_path(data_date: date) -> Path:

    file_name = (
        f"chirps-v{PRODUCT_VERSION}.{PRODUCT_NAME}."
        f"{data_date:%Y.%m.%d}.tif"
    )

    return BRONZE_DIR / file_name


# ============================================================
# 3. AUDIT ONE RASTER
# ============================================================

def audit_raster(data_date: date) -> dict:

    raster_path = get_raster_path(data_date)

    print("\n" + "=" * 65)
    print("RASTER QUALITY AUDIT:", data_date)
    print("=" * 65)

    if not raster_path.exists():
        raise FileNotFoundError(
            f"Raster not found: {raster_path}"
        )

    with rasterio.open(raster_path) as dataset:

        if dataset.count != 1:
            raise ValueError(
                "Expected exactly one raster band."
            )

        if dataset.crs is None or dataset.crs.to_epsg() != 4326:
            raise ValueError("Unexpected CRS.")

        # Read raster values.
        values = dataset.read(1)

        # Read the raster's validity mask.
        raster_mask = dataset.read_masks(1)

        total_pixels = values.size

        masked_pixels = int(
            np.count_nonzero(raster_mask == 0)
        )

        nan_pixels = int(
            np.count_nonzero(np.isnan(values))
        )

        positive_inf_pixels = int(
            np.count_nonzero(np.isposinf(values))
        )

        negative_inf_pixels = int(
            np.count_nonzero(np.isneginf(values))
        )

        sentinel_pixels = int(
            np.count_nonzero(values == MISSING_SENTINEL)
        )

        # Valid pixels for rainfall statistics.
        valid_mask = (
            (raster_mask != 0)
            & np.isfinite(values)
            & (values != MISSING_SENTINEL)
        )

        valid_values = values[valid_mask]

        valid_pixels = int(valid_values.size)

        negative_pixels = int(
            np.count_nonzero(valid_values < 0)
        )

        zero_pixels = int(
            np.count_nonzero(valid_values == 0)
        )

        positive_pixels = int(
            np.count_nonzero(valid_values > 0)
        )

        if valid_pixels > 0:

            minimum = float(np.min(valid_values))
            maximum = float(np.max(valid_values))
            mean = float(np.mean(valid_values))
            median = float(np.median(valid_values))

        else:

            minimum = ""
            maximum = ""
            mean = ""
            median = ""

        # Indicators requiring further investigation.
        requires_review = (
            masked_pixels > 0
            or nan_pixels > 0
            or positive_inf_pixels > 0
            or negative_inf_pixels > 0
            or sentinel_pixels > 0
            or negative_pixels > 0
            or valid_pixels == 0
        )

        quality_status = (
            "REVIEW"
            if requires_review
            else "PASS"
        )

        result = {
            "date": data_date.isoformat(),
            "quality_status": quality_status,
            "file_size_bytes": raster_path.stat().st_size,
            "width": dataset.width,
            "height": dataset.height,
            "crs": str(dataset.crs),
            "nodata_metadata": dataset.nodata,
            "total_pixels": total_pixels,
            "masked_pixels": masked_pixels,
            "nan_pixels": nan_pixels,
            "positive_inf_pixels": positive_inf_pixels,
            "negative_inf_pixels": negative_inf_pixels,
            "sentinel_pixels": sentinel_pixels,
            "valid_pixels": valid_pixels,
            "negative_pixels": negative_pixels,
            "zero_pixels": zero_pixels,
            "positive_pixels": positive_pixels,
            "minimum": minimum,
            "maximum": maximum,
            "mean": mean,
            "median": median,
        }

    # Display audit results.
    for key, value in result.items():
        print(f"{key}: {value}")

    return result


# ============================================================
# 4. SAVE AUDIT REPORT
# ============================================================

def save_audit_report(results: list[dict]) -> None:

    SILVER_DIR.mkdir(parents=True, exist_ok=True)

    columns = list(results[0].keys())

    existing_records = {}

    if AUDIT_FILE.exists():

        with AUDIT_FILE.open(
            "r",
            newline="",
            encoding="utf-8",
        ) as file:

            reader = csv.DictReader(file)

            for record in reader:

                if record.get("date"):
                    existing_records[record["date"]] = record

    # Update existing dates without duplicates.
    for result in results:
        existing_records[result["date"]] = result

    temporary_file = AUDIT_FILE.with_suffix(".tmp")

    with temporary_file.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns,
        )

        writer.writeheader()

        for record_date in sorted(existing_records):
            writer.writerow(existing_records[record_date])

    os.replace(temporary_file, AUDIT_FILE)

    print("\nAudit report saved:", AUDIT_FILE)


# ============================================================
# 5. DATE RANGE AUDIT
# ============================================================

def run_audit(
    start_date: date,
    end_date: date,
) -> int:

    if end_date <= start_date:
        raise ValueError(
            "End date must be later than start date."
        )

    results = []
    failed = []

    current_date = start_date

    while current_date < end_date:

        try:

            result = audit_raster(current_date)
            results.append(result)

        except Exception as error:

            failed.append({
                "date": current_date.isoformat(),
                "error": str(error),
            })

            print("AUDIT FAILED:", current_date)
            print("Error:", error)

        current_date += timedelta(days=1)

    if results:
        save_audit_report(results)

    print("\n" + "=" * 65)
    print("RASTER QUALITY AUDIT SUMMARY")
    print("=" * 65)

    print("Dates requested:", (end_date - start_date).days)
    print("Audited successfully:", len(results))
    print("Failed:", len(failed))

    print(
        "PASS:",
        sum(r["quality_status"] == "PASS" for r in results),
    )

    print(
        "REVIEW:",
        sum(r["quality_status"] == "REVIEW" for r in results),
    )

    if failed:
        print("\nFAILED DATES:")
        for item in failed:
            print(item)

    return 1 if failed else 0


# ============================================================
# 6. COMMAND LINE INTERFACE
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="CHIRPS Raster Quality Audit"
    )

    parser.add_argument(
        "--start-date",
        required=True,
        help="Start date: YYYY-MM-DD",
    )

    parser.add_argument(
        "--end-date",
        required=True,
        help="End date (exclusive): YYYY-MM-DD",
    )

    args = parser.parse_args()

    start_date = date.fromisoformat(args.start_date)
    end_date = date.fromisoformat(args.end_date)

    exit_code = run_audit(start_date, end_date)

    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
