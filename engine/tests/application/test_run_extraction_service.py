"""Tests of RunExtractionService: which jobs of an extraction run, and what happens when one fails."""

import pytest
from doubles import MemoryExtractions, MemoryJobs, RecordingRunLog

from application.ports.repositories.extraction_repository import InvalidExtractionError
from application.ports.repositories.job_repository import InvalidJobError
from application.services.run_extraction_service import (
    ExtractionsFailedError,
    JobsFailedError,
    RunExtractionService,
)
from application.services.run_job_service import NotFoundError
from domain import Destination, Extraction, Job, Location, Origin


class RecordingRunJob:
    """Stands in for RunJobService: reads the job, as it does, writes down the ones run, and fails those in
    `broken`."""

    def __init__(self, jobs: MemoryJobs, broken: tuple[str, ...] = ()) -> None:
        self.ran: list[str] = []
        self._jobs = jobs
        self._broken = broken

    def execute(self, extraction: str, name: str) -> None:
        self._jobs.find(extraction, name)
        self.ran.append(f"{extraction}/{name}")
        if name in self._broken:
            raise RuntimeError(f"{name} is broken")


def job(extraction: str, name: str, enabled: bool = True) -> Job:
    nowhere = Location("memory")
    return Job(extraction, name, Origin(nowhere, "csv"), Destination(nowhere, "csv"), enabled=enabled)


def service(
    extractions: MemoryExtractions, jobs: MemoryJobs, run_job: RecordingRunJob, run_log: RecordingRunLog | None = None
) -> RunExtractionService:
    return RunExtractionService(extractions, jobs, run_job, run_log or RecordingRunLog())


def test_runs_the_enabled_jobs_of_the_extraction():
    """
    Checks: running an extraction runs its enabled jobs, and neither its disabled one nor those of another
    extraction.

    If it fails: a job turned off would keep running, or an extraction would leave some of its jobs without
    running.
    """
    jobs = MemoryJobs(job("shop", "sales"), job("shop", "stock"), job("shop", "old", enabled=False), job("gym", "sets"))
    extractions = MemoryExtractions(Extraction("shop", ("old", "sales", "stock")), Extraction("gym", ("sets",)))
    run_job = RecordingRunJob(jobs)

    service(extractions, jobs, run_job).execute("shop")

    assert run_job.ran == ["shop/sales", "shop/stock"]


def test_a_disabled_extraction_runs_if_asked_for():
    """
    Checks: an extraction with enabled False, asked for by its name, runs.

    If it fails: an extraction turned off couldn't be tried by hand before turning it on.
    """
    jobs = MemoryJobs(job("shop", "sales"))
    run_job = RecordingRunJob(jobs)

    service(
        MemoryExtractions(Extraction("shop", ("sales",), enabled=False)), jobs, run_job
    ).execute("shop")

    assert run_job.ran == ["shop/sales"]


def test_an_extraction_that_does_not_exist_fails():
    """
    Checks: running an extraction that isn't there fails with a NotFoundError.

    If it fails: a mistyped name would end as if the extraction had run.
    """
    jobs = MemoryJobs()

    with pytest.raises(NotFoundError):
        service(MemoryExtractions(), jobs, RecordingRunJob(jobs)).execute("shpo")


def test_a_job_that_fails_does_not_stop_the_others():
    """
    Checks: with a job that fails, one that can't be read and two that work, the two run, and the error at the
    end counts the four, names only the two wrong ones, and has the error of each.

    If it fails: a broken job would leave the rest without their data that day, or nobody would know which of
    them failed nor why.
    """
    jobs = MemoryJobs(job("shop", "broken"), job("shop", "sales"), job("shop", "stock"))
    jobs.jobs["shop", "draft"] = InvalidJobError("it has no origin")
    run_job = RecordingRunJob(jobs, broken=("broken",))
    shop = Extraction("shop", ("broken", "draft", "sales", "stock"))

    with pytest.raises(JobsFailedError) as error:
        service(MemoryExtractions(shop), jobs, run_job).execute("shop")

    assert run_job.ran == ["shop/broken", "shop/sales", "shop/stock"]
    assert error.value.summary == "shop: 2 of 4 jobs failed (broken, draft)"
    assert "broken is broken" in str(error.value)
    assert "it has no origin" in str(error.value)


def test_a_disabled_job_that_cannot_be_read_is_skipped():
    """
    Checks: an invalid job that is disabled isn't run and doesn't count as a failure.

    If it fails: an unfinished job, turned off until its variables exist, would send an e-mail every day.
    """
    jobs = MemoryJobs(job("shop", "sales"))
    jobs.jobs["shop", "draft"] = InvalidJobError("draft", enabled=False)
    run_job = RecordingRunJob(jobs)

    service(MemoryExtractions(Extraction("shop", ("draft", "sales"))), jobs, run_job).execute("shop")

    assert run_job.ran == ["shop/sales"]


def test_without_a_name_every_enabled_extraction_runs():
    """
    Checks: execute_enabled runs the enabled extractions, also those without a schedule, and not the disabled
    one.

    If it fails: `run` would leave out part of what is active, or run what is turned off.
    """
    jobs = MemoryJobs(job("gym", "sets"), job("old", "rows"), job("shop", "sales"))
    extractions = MemoryExtractions(
        Extraction("gym", ("sets",)), Extraction("old", ("rows",), enabled=False), Extraction("shop", ("sales",))
    )
    run_job = RecordingRunJob(jobs)

    service(extractions, jobs, run_job).execute_enabled()

    assert run_job.ran == ["gym/sets", "shop/sales"]


def test_an_extraction_that_fails_does_not_stop_the_others():
    """
    Checks: with an extraction that can't be read, one with a failed job and one that works, execute_enabled
    runs the last one too, and its error names the other two.

    If it fails: one wrong file would leave every other extraction without running, or `run` would end as if
    everything had gone well.
    """
    jobs = MemoryJobs(job("gym", "sets"), job("shop", "sales"))
    extractions = MemoryExtractions(Extraction("gym", ("sets",)), Extraction("shop", ("sales",)))
    extractions.extractions["draft"] = InvalidExtractionError("wrong cron")
    run_job = RecordingRunJob(jobs, broken=("sets",))

    with pytest.raises(ExtractionsFailedError, match="draft, gym"):
        service(extractions, jobs, run_job).execute_enabled()

    assert run_job.ran == ["gym/sets", "shop/sales"]


def test_every_extraction_that_runs_has_its_log():
    """
    Checks: execute_enabled opens one log for each extraction it runs, however many jobs it has, and one for
    the one that can't be read, but none for the disabled one. Asking for one that doesn't exist opens none.

    If it fails: a failure would leave no log, two extractions would share one, or a mistyped name would leave
    a folder of logs.
    """
    jobs, run_log = MemoryJobs(job("gym", "sets"), job("shop", "sales"), job("shop", "stock")), RecordingRunLog()
    extractions = MemoryExtractions(
        Extraction("gym", ("sets",)), Extraction("off", (), enabled=False), Extraction("shop", ("sales", "stock"))
    )
    extractions.extractions["draft"] = InvalidExtractionError("wrong cron")
    run_extraction = service(extractions, jobs, RecordingRunJob(jobs), run_log)

    with pytest.raises(ExtractionsFailedError):
        run_extraction.execute_enabled()
    with pytest.raises(NotFoundError):
        run_extraction.execute("shpo")

    assert run_log.executions == [("draft", None), ("gym", None), ("shop", None)]
