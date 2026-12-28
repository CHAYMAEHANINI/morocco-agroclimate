from pathlib import Path
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from datetime import date, timedelta
import argparse
import csv
import json
import os

import numpy as np
import rasterio
from rasterio.features import geometry_mask
from dotenv import load_dotenv
from google.cloud import storage


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

PRODUCT_VERSION = os.getenv("CHIRPS_VERSION")
PRODUCT_NAME = os.getenv("CHIRPS_PRODUCT")

BRONZE_DIR = (
    PROJECT_ROOT / "data" / "local" / "bronze" / "chirps"
)

SILVER_DIR = (
    PROJECT_ROOT / "data" / "local" / "silver" / "chirps"
)

BOUNDARY_FILE = (
    PROJECT_ROOT
    / "data"
    / "reference"
    / "boundaries"
    / "morocco_adm0.geojson"
)

AUDIT_FILE = SILVER_DIR / "quality_audit.csv"

MISSING_SENTINEL = -9999


# ============================================================
# 2. LOAD MOROCCO GEOMETRY
# ============================================================

def load_morocco_geometry() -> dict:

    if not BOUNDARY_FILE.exists():
        raise FileNotFoundError(
            f"Morocco boundary not found: {BOUNDARY_FILE}"
        )

    with BOUNDARY_FILE.open("r", encoding="utf-8") as file:
        geojson = json.load(file)

    if geojson.get("type") != "FeatureCollection":
        raise ValueError("Expected a GeoJSON FeatureCollection.")

    features = geojson.get("features", [])

    if len(features) != 1:
        raise ValueError(
            f"Expected one Morocco feature, found {len(features)}."
        )

    feature = features[0]

    properties = feature.get("properties", {})

    if properties.get("shapeISO") != "MAR":
        raise ValueError("GeoJSON feature is not Morocco (MAR).")

    geometry = feature.get("geometry")

    if not geometry:
        raise ValueError("Morocco geometry is missing.")

    if geometry.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("Unsupported Morocco geometry type.")

    return geometry


# ============================================================
# 3. BUILD FILE PATH
# ============================================================

def get_raster_path(data_date: date) -> Path:

    file_name = (
        f"chirps-v{PRODUCT_VERSION}.{PRODUCT_NAME}."
        f"{data_date:%Y.%m.%d}.tif"
    )

    return BRONZE_DIR / file_name


@contextmanager
def raster_file(data_date: date):
    """Yield the local raster, or a temporary copy from GCS."""

    local_path = get_raster_path(data_date)

    if local_path.exists():
        yield local_path
        return

    object_name = (
        f"bronze/chirps/version={PRODUCT_VERSION}/"
        f"product={PRODUCT_NAME}/"
        f"year={data_date:%Y}/month={data_date:%m}/"
        f"day={data_date:%d}/{local_path.name}"
    )

    client = storage.Client(project=os.getenv("GCP_PROJECT_ID"))
    blob = client.bucket(os.getenv("GCS_BUCKET_NAME")).blob(object_name)

    with TemporaryDirectory() as folder:
        temporary_path = Path(folder) / local_path.name
        blob.download_to_filename(str(temporary_path))
        yield temporary_path


# ============================================================
# 4. AUDIT ONE RASTER
# ============================================================

def audit_raster(
    data_date: date,
    morocco_geometry: dict,
) -> dict:

    print("\n" + "=" * 65)
    print("RASTER QUALITY AUDIT:", data_date)
    print("=" * 65)

    with raster_file(data_date) as raster_path:

        with rasterio.open(raster_path) as dataset:

            if dataset.count != 1:
                raise ValueError("Expected exactly one raster band.")

            if dataset.crs is None or dataset.crs.to_epsg() != 4326:
                raise ValueError("Unexpected CRS. Expected EPSG:4326.")

            values = dataset.read(1)
            raster_mask = dataset.read_masks(1)

            # ----------------------------------------------------
            # A. GLOBAL RASTER METRICS
            # ----------------------------------------------------

            total_pixels = int(values.size)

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

            global_negative_pixels = int(
                np.count_nonzero(
                    (raster_mask != 0)
                    & np.isfinite(values)
                    & (values < 0)
                    & (values != MISSING_SENTINEL)
                )
            )

            global_valid_mask = (
                (raster_mask != 0)
                & np.isfinite(values)
                & (values != MISSING_SENTINEL)
                & (values >= 0)
            )

            global_valid_values = values[global_valid_mask]

            # Sentinel is recorded but is not automatically a failure.
            raster_integrity_status = (
                "REVIEW"
                if (
                    masked_pixels > 0
                    or nan_pixels > 0
                    or positive_inf_pixels > 0
                    or negative_inf_pixels > 0
                    or global_negative_pixels > 0
                    or global_valid_values.size == 0
                )
                else "PASS"
            )

            # ----------------------------------------------------
            # B. MOROCCO SPATIAL MASK
            # ----------------------------------------------------

            morocco_mask = geometry_mask(
                [morocco_geometry],
                out_shape=(dataset.height, dataset.width),
                transform=dataset.transform,
                invert=True,
                all_touched=False,
            )

            morocco_total_pixels = int(
                np.count_nonzero(morocco_mask)
            )

            morocco_values = values[morocco_mask]
            morocco_raster_mask = raster_mask[morocco_mask]

            # ----------------------------------------------------
            # C. CLASSIFY MOROCCO PIXELS
            # ----------------------------------------------------

            inside_raster_masked = morocco_raster_mask == 0

            inside_nan = (
                np.isnan(morocco_values)
                & ~inside_raster_masked
            )

            inside_positive_inf = (
                np.isposinf(morocco_values)
                & ~inside_raster_masked
            )

            inside_negative_inf = (
                np.isneginf(morocco_values)
                & ~inside_raster_masked
            )

            inside_sentinel = (
                (morocco_values == MISSING_SENTINEL)
                & ~inside_raster_masked
            )

            inside_negative = (
                (morocco_values < 0)
                & (morocco_values != MISSING_SENTINEL)
                & np.isfinite(morocco_values)
                & ~inside_raster_masked
            )

            # Only valid, non-negative rainfall values.
            morocco_valid_mask = (
                ~inside_raster_masked
                & np.isfinite(morocco_values)
                & (morocco_values != MISSING_SENTINEL)
                & (morocco_values >= 0)
            )

            morocco_valid_values = morocco_values[
                morocco_valid_mask
            ]

            morocco_valid_pixels = int(
                morocco_valid_values.size
            )

            morocco_masked_pixels = int(
                np.count_nonzero(inside_raster_masked)
            )

            morocco_nan_pixels = int(
                np.count_nonzero(inside_nan)
            )

            morocco_positive_inf_pixels = int(
                np.count_nonzero(inside_positive_inf)
            )

            morocco_negative_inf_pixels = int(
                np.count_nonzero(inside_negative_inf)
            )

            morocco_sentinel_pixels = int(
                np.count_nonzero(inside_sentinel)
            )

            morocco_negative_pixels = int(
                np.count_nonzero(inside_negative)
            )

            morocco_zero_pixels = int(
                np.count_nonzero(morocco_valid_values == 0)
            )

            morocco_positive_pixels = int(
                np.count_nonzero(morocco_valid_values > 0)
            )

            # ----------------------------------------------------
            # D. MOROCCO RAINFALL STATISTICS
            # ----------------------------------------------------

            if morocco_valid_pixels > 0:

                morocco_minimum = float(
                    np.min(morocco_valid_values)
                )

                morocco_maximum = float(
                    np.max(morocco_valid_values)
                )

                morocco_mean = float(
                    np.mean(morocco_valid_values)
                )

                morocco_median = float(
                    np.median(morocco_valid_values)
                )

            else:

                morocco_minimum = ""
                morocco_maximum = ""
                morocco_mean = ""
                morocco_median = ""

            # ----------------------------------------------------
            # E. QUALITY DECISIONS
            # ----------------------------------------------------

            morocco_quality_status = (
                "REVIEW"
                if (
                    morocco_masked_pixels > 0
                    or morocco_nan_pixels > 0
                    or morocco_positive_inf_pixels > 0
                    or morocco_negative_inf_pixels > 0
                    or morocco_sentinel_pixels > 0
                    or morocco_negative_pixels > 0
                    or morocco_valid_pixels == 0
                )
                else "PASS"
            )

            quality_status = (
                "PASS"
                if (
                    raster_integrity_status == "PASS"
                    and morocco_quality_status == "PASS"
                )
                else "REVIEW"
            )

            # ----------------------------------------------------
            # F. PIXEL RECONCILIATION
            # ----------------------------------------------------

            morocco_classified_pixels = (
                morocco_valid_pixels
                + morocco_masked_pixels
                + morocco_nan_pixels
                + morocco_positive_inf_pixels
                + morocco_negative_inf_pixels
                + morocco_sentinel_pixels
                + morocco_negative_pixels
            )

            pixel_count_check = (
                morocco_classified_pixels == morocco_total_pixels
            )

            if not pixel_count_check:
                morocco_quality_status = "REVIEW"
                quality_status = "REVIEW"

            # ----------------------------------------------------
            # G. AUDIT RESULT
            # ----------------------------------------------------

            result = {
                "date": data_date.isoformat(),
                "quality_status": quality_status,
                "raster_integrity_status": raster_integrity_status,
                "morocco_quality_status": morocco_quality_status,

                "file_size_bytes": raster_path.stat().st_size,
                "width": dataset.width,
                "height": dataset.height,
                "crs": str(dataset.crs),
                "nodata_metadata": dataset.nodata,

                "global_total_pixels": total_pixels,
                "global_masked_pixels": masked_pixels,
                "global_nan_pixels": nan_pixels,
                "global_positive_inf_pixels": positive_inf_pixels,
                "global_negative_inf_pixels": negative_inf_pixels,
                "global_sentinel_pixels": sentinel_pixels,
                "global_negative_pixels": global_negative_pixels,
                "global_valid_pixels": int(global_valid_values.size),

                "morocco_total_pixels": morocco_total_pixels,
                "morocco_masked_pixels": morocco_masked_pixels,
                "morocco_nan_pixels": morocco_nan_pixels,
                "morocco_positive_inf_pixels": morocco_positive_inf_pixels,
                "morocco_negative_inf_pixels": morocco_negative_inf_pixels,
                "morocco_sentinel_pixels": morocco_sentinel_pixels,
                "morocco_negative_pixels": morocco_negative_pixels,
                "morocco_valid_pixels": morocco_valid_pixels,
                "morocco_zero_pixels": morocco_zero_pixels,
                "morocco_positive_pixels": morocco_positive_pixels,

                "morocco_minimum_mm": morocco_minimum,
                "morocco_maximum_mm": morocco_maximum,
                "morocco_mean_mm": morocco_mean,
                "morocco_median_mm": morocco_median,

                "morocco_pixel_count_check": pixel_count_check,
            }

        for key, value in result.items():
            print(f"{key}: {value}")

        return result


# ============================================================
# 5. SAVE AUDIT REPORT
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
# 6. DATE RANGE AUDIT
# ============================================================

def run_audit(
    start_date: date,
    end_date: date,
) -> int:

    if end_date <= start_date:
        raise ValueError(
            "End date must be later than start date."
        )

    morocco_geometry = load_morocco_geometry()

    results = []
    failed = []

    current_date = start_date

    while current_date < end_date:

        try:
            result = audit_raster(
                current_date,
                morocco_geometry,
            )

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

    print(
        "Morocco PASS:",
        sum(
            r["morocco_quality_status"] == "PASS"
            for r in results
        ),
    )

    print(
        "Raster integrity PASS:",
        sum(
            r["raster_integrity_status"] == "PASS"
            for r in results
        ),
    )

    if failed:
        print("\nFAILED DATES:")
        for item in failed:
            print(item)

    return 1 if failed else 0


# ============================================================
# 7. COMMAND LINE INTERFACE
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="CHIRPS Morocco Raster Quality Audit"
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