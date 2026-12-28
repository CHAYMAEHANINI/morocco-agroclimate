"""Offline tests for the regional statistics."""

from contextlib import contextmanager
from datetime import date

import numpy as np
import rasterio
from rasterio.transform import from_origin

from tests import test_ingestion  # noqa: F401  (sets test variables)
from ingestion.src import chirps_regions_to_bigquery as regions_loader


def write_world_raster(path):
    with rasterio.open(
        path, "w", driver="GTiff", width=400, height=340, count=1,
        dtype="float32", crs="EPSG:4326", compress="lzw",
        transform=from_origin(-18, 37, 0.05, 0.05),
    ) as dataset:
        dataset.write(np.full((340, 400), 2.0, "float32"), 1)


def test_twelve_regions_cover_the_national_mask(tmp_path):
    raster = tmp_path / "rain.tif"
    write_world_raster(raster)

    rows = regions_loader.region_rows(
        date(2024, 1, 1), raster, regions_loader.load_regions()
    )

    assert len({row["region_code"] for row in rows}) == 12
    assert sum(row["total_pixels"] for row in rows) == 25398
    assert all(row["mean_mm"] == 2.0 for row in rows)


def test_interrupted_download_is_retried(monkeypatch):
    attempts = []

    @contextmanager
    def flaky(data_date):
        attempts.append(1)
        if len(attempts) == 1:
            raise TimeoutError("cut")
        yield "path"

    monkeypatch.setattr(regions_loader, "raster_file", flaky)
    monkeypatch.setattr(regions_loader, "region_rows", lambda *a: ["row"])
    monkeypatch.setattr(regions_loader.time, "sleep", lambda s: None)

    assert regions_loader.process_date(date(2024, 1, 1), []) == ["row"]
    assert len(attempts) == 2
