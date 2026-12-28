"""Offline tests for the BigQuery loader, with a fake client."""

from datetime import date

import pytest

from tests import test_ingestion  # noqa: F401  (sets test variables)
from ingestion.src import chirps_to_bigquery as loader


class Job:
    def __init__(self, rows=()):
        self.rows = rows

    def result(self):
        return self.rows


class FakeClient:
    def __init__(self, existing=()):
        self.existing = [{"date": day} for day in existing]
        self.loaded = []
        self.queries = []
        self.deleted = []

    def create_table(self, table, exists_ok):
        pass

    def query(self, sql):
        self.queries.append(sql)
        return Job(self.existing)

    def load_table_from_json(self, rows, table, job_config):
        self.loaded.extend(rows)
        return Job()

    def delete_table(self, table, not_found_ok):
        self.deleted.append(table)


AUDIT = {
    "morocco_mean_mm": 0.5,
    "morocco_median_mm": 0.0,
    "morocco_minimum_mm": 0.0,
    "morocco_maximum_mm": 3.0,
    "morocco_valid_pixels": 10,
    "morocco_positive_pixels": 4,
    "quality_status": "PASS",
}


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient(existing=[date(2024, 1, 1)])
    monkeypatch.setattr(loader.bigquery, "Client", lambda **k: fake)
    monkeypatch.setattr(loader, "load_morocco_geometry", dict)
    monkeypatch.setattr(loader, "audit_raster", lambda day, shape: AUDIT)
    return fake


def test_loaded_dates_are_skipped(client):
    assert loader.run(date(2024, 1, 1), date(2024, 1, 4)) == 0
    assert [row["date"] for row in client.loaded] == [
        "2024-01-02", "2024-01-03",
    ]
    assert client.queries[-1].startswith("MERGE")
    assert len(client.deleted) == 1


def test_missing_statistics_become_null():
    row = loader.build_row(
        date(2024, 1, 1), {**AUDIT, "morocco_mean_mm": ""}, "bucket"
    )

    assert row["mean_mm"] is None
    assert set(row) == {field.name for field in loader.SCHEMA}
