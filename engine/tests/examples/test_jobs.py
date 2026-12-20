"""Tests of the jobs of examples/, copied to a workspace as the README says."""

import csv
import shutil
from pathlib import Path

import pytest

import main
from infrastructure.adapters.repositories.job_repositories.yaml_job_repository import YamlJobRepository

EXAMPLES = Path(__file__).parents[3] / "examples"


@pytest.fixture
def workspace(tmp_path, monkeypatch, web) -> Path:
    monkeypatch.setenv("DELIVERY_URL", f"{web.url}/raw")
    monkeypatch.setenv("DELIVERY_AUTH", "producer:change-me")
    for folder in ("jobs", "transforms"):
        shutil.copytree(EXAMPLES / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def test_every_example_is_valid(workspace):
    """
    Checks: every job of the examples can be read, and the only one that is served without touching it is
    series_gimnasio: the ones of Garmin are disabled, and simpsons_personajes has no schedule.

    If it fails: copying the examples would stop the server, or make it fail every day for lack of a session.
    """
    jobs = YamlJobRepository(workspace / "jobs").find_all()

    assert len(jobs) == len(list((EXAMPLES / "jobs").glob("*.yaml")))
    assert [job.name for job in jobs if job.enabled and job.schedule] == ["series_gimnasio"]


def test_the_example_excel_is_delivered(workspace, web):
    """
    Checks: the Excel of the examples, left in data/input/series_gimnasio/, is delivered as a CSV with its
    valid series to ${DELIVERY_URL}/series_gimnasio, and moved to done/.

    If it fails: the example that chains Hermes with whatever receives its files would deliver nothing.
    """
    folder = workspace / "data" / "input" / "series_gimnasio"
    folder.mkdir(parents=True)
    shutil.copy(EXAMPLES / "input" / "series_gimnasio" / "ejemplo.xlsx", folder)

    main.build_run_job_service(YamlJobRepository(workspace / "jobs"), workspace).execute("series_gimnasio")

    [request] = web.requests
    assert (request.method, request.path) == ("POST", "/raw/series_gimnasio")
    rows = list(csv.DictReader(request.body.decode("utf-8").splitlines()))
    assert len(rows) == 455
    assert rows[0] == {"fecha": "2026-09-28", "num": "1", "ejercicio": "Press banca", "peso": "60.0", "reps": "9.0",
                       "rir": "2.5", "rpe": "7.5"}
    assert [entry.name for entry in folder.iterdir()] == ["done"]
