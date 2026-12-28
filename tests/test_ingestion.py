"""Offline tests: no network and no Google Cloud account needed."""

import os
from datetime import date

import numpy as np
import pytest
import rasterio
import requests
from rasterio.transform import from_origin

os.environ.update(
    GCP_PROJECT_ID="test-project",
    GCS_BUCKET_NAME="test-bucket",
    GCP_REGION="europe-west1",
    CHIRPS_VERSION="3.0",
    CHIRPS_PRODUCT="rnl",
    CHIRPS_BASE_URL="https://example.invalid",
)

from ingestion.src import chirps_to_bronze as ingestion  # noqa: E402


class FakeBlob:
    def __init__(self, size, metadata):
        self.size = size
        self.metadata = metadata

    def reload(self):
        pass


def write_raster(path):
    with rasterio.open(
        path, "w", driver="GTiff", width=400, height=500, count=1,
        dtype="float32", crs="EPSG:4326",
        transform=from_origin(-18, 37, 0.05, 0.05),
    ) as dataset:
        dataset.write(np.ones((500, 400), "float32"), 1)


def test_paths_are_partitioned_by_date():
    paths = ingestion.build_paths(date(2024, 2, 9))

    assert paths["gcs_object"].endswith(
        "year=2024/month=02/day=09/chirps-v3.0.rnl.2024.02.09.tif"
    )


def test_end_date_is_exclusive():
    dates = ingestion.generate_dates(date(2024, 1, 1), date(2026, 1, 1))

    assert len(dates) == 731
    assert dates[-1] == date(2025, 12, 31)


def test_truncated_raster_is_rejected(tmp_path):
    good = tmp_path / "good.tif"
    write_raster(good)
    bad = tmp_path / "bad.tif"
    bad.write_bytes(good.read_bytes()[: good.stat().st_size // 2])

    ingestion.validate_raster(good)

    with pytest.raises(rasterio.errors.RasterioIOError):
        ingestion.validate_raster(bad)


@pytest.mark.parametrize(
    "size, checksum", [(1, "abc"), (3, "other")]
)
def test_wrong_gcs_object_is_rejected(tmp_path, size, checksum):
    local_file = tmp_path / "file.tif"
    local_file.write_bytes(b"abc")

    with pytest.raises(RuntimeError):
        ingestion.verify_blob(
            FakeBlob(size, {"sha256": checksum}), local_file, "abc"
        )


def test_interrupted_download_is_retried(tmp_path, monkeypatch):
    attempts = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            attempts.append(1)
            if len(attempts) == 1:
                raise requests.exceptions.ChunkedEncodingError("cut")
            yield b"data"

    monkeypatch.setattr(ingestion, "BRONZE_DIR", tmp_path)
    monkeypatch.setattr(ingestion.requests, "get", lambda *a, **k: Response())
    monkeypatch.setattr(ingestion.time, "sleep", lambda seconds: None)

    result = ingestion.download_chirps(
        date(2024, 1, 1), "https://example.invalid/f.tif", tmp_path / "f.tif"
    )

    assert result.read_bytes() == b"data"
    assert len(attempts) == 2
