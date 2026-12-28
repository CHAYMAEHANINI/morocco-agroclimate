"""Offline tests for the pipeline runner."""

from datetime import date

import pytest

from tests import test_ingestion  # noqa: F401  (sets test variables)
from ingestion.src import run_pipeline as pipeline


@pytest.fixture
def calls(monkeypatch):
    done = []

    def step(name):
        return lambda start, end: done.append((name, start, end)) or 0

    monkeypatch.setattr(pipeline, "run_batch", step("bronze"))
    monkeypatch.setattr(pipeline.national, "run", step("national"))
    monkeypatch.setattr(pipeline.regions, "run", step("regions"))
    monkeypatch.setattr(pipeline, "run_dbt", lambda: done.append("dbt") or 0)
    monkeypatch.setattr(
        pipeline, "loaded_in_both", lambda: {date(2024, 1, 1)}
    )
    return done


def test_only_new_published_dates_are_processed(calls, monkeypatch):
    monkeypatch.setattr(
        pipeline, "is_published", lambda day: day < date(2024, 1, 4)
    )

    assert pipeline.run() == 0
    assert calls[0] == ("bronze", date(2024, 1, 2), date(2024, 1, 4))
    assert calls[-1] == "dbt"


def test_nothing_new_does_nothing(calls, monkeypatch):
    monkeypatch.setattr(pipeline, "is_published", lambda day: False)

    assert pipeline.run() == 0
    assert calls == []


def test_failed_step_stops_the_pipeline(calls, monkeypatch):
    monkeypatch.setattr(pipeline.national, "run", lambda start, end: 1)

    assert pipeline.run(date(2024, 1, 2), date(2024, 1, 3)) == 1
    assert "dbt" not in calls
