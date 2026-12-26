"""Tests of the extractions of examples/, copied to a workspace as the README says."""

import csv
import shutil
from pathlib import Path

import pytest

import main
from infrastructure.adapters.repositories.extraction_repositories.yaml_extraction_repository import (
    YamlExtractionRepository,
)
from infrastructure.adapters.repositories.job_repositories.yaml_job_repository import YamlJobRepository

EXAMPLES = Path(__file__).parents[3] / "examples"


@pytest.fixture
def workspace(tmp_path, monkeypatch, web) -> Path:
    monkeypatch.setenv("DELIVERY_URL", f"{web.url}/raw")
    monkeypatch.setenv("DELIVERY_AUTH", "producer:change-me")
    shutil.copytree(
        EXAMPLES / "extractions", tmp_path / "extractions", ignore=shutil.ignore_patterns("__pycache__")
    )
    return tmp_path


def test_every_example_is_valid(workspace):
    """
    Checks: every extraction and every job of the examples can be read, and the only job that is served without
    touching anything is health/series_gimnasio: the ones of Garmin are disabled, and simpsons has no schedule.

    If it fails: the examples, once copied, would fail every day, for being wrong or for lack of a session.
    """
    extractions = YamlExtractionRepository(workspace / "extractions").find_all()
    jobs = YamlJobRepository(workspace / "extractions").find_all()

    assert {extraction.name: len(extraction.jobs) for extraction in extractions} == {"health": 3, "simpsons": 1}
    assert len(jobs) == 4
    served = {extraction.name for extraction in extractions if extraction.enabled and extraction.schedule}
    assert [job.id for job in jobs if job.enabled and job.extraction in served] == ["health/series_gimnasio"]


def test_the_example_excel_is_delivered(workspace, web):
    """
    Checks: the Excel of the examples, left in data/input/series_gimnasio/, is delivered as a CSV with its
    valid series to ${DELIVERY_URL}/series_gimnasio, and moved to done/.

    If it fails: the example that chains Hermes with whatever receives its files would deliver nothing.
    """
    folder = workspace / "data" / "input" / "series_gimnasio"
    folder.mkdir(parents=True)
    shutil.copy(EXAMPLES / "input" / "series_gimnasio" / "ejemplo.xlsx", folder)

    jobs = YamlJobRepository(workspace / "extractions")
    main.build_run_job_service(jobs, workspace).execute("health", "series_gimnasio")

    [request] = web.requests
    assert (request.method, request.path) == ("POST", "/raw/series_gimnasio")
    rows = list(csv.DictReader(request.body.decode("utf-8").splitlines()))
    assert len(rows) == 455
    assert rows[0] == {"fecha": "2026-09-28", "num": "1", "ejercicio": "Press banca", "peso": "60.0", "reps": "9.0",
                       "rir": "2.5", "rpe": "7.5"}
    assert [entry.name for entry in folder.iterdir()] == ["done"]
