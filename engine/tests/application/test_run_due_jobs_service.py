"""Tests of RunDueJobsService: one pass of the server mode."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from doubles import MemoryJobs, RecordingNotifier

from application.ports.repositories.job_repository import InvalidJobError
from application.services.run_due_jobs_service import RunDueJobsService
from domain import Destination, Job, Location, Origin, Schedule

NOON = datetime(2026, 3, 10, 12, tzinfo=timezone.utc)
SIX = datetime(2026, 3, 11, 6, tzinfo=timezone.utc)


class RecordingRunJob:
    """Stands in for RunJobService: writes down the jobs run, and fails those in `broken`."""

    def __init__(self, broken: tuple[str, ...] = ()) -> None:
        self.ran: list[str] = []
        self._broken = broken

    def execute(self, name: str) -> None:
        self.ran.append(name)
        if name in self._broken:
            raise RuntimeError(f"{name} is broken")


def job(name: str, cron: str | None = "0 6 * * *", enabled: bool = True) -> Job:
    nowhere = Location("memory")
    return Job(name, Origin(nowhere, "csv"), Destination(nowhere, "csv"),
               schedule=None if cron is None else Schedule(cron, "UTC"), enabled=enabled)


def server(jobs: MemoryJobs, run_job: RecordingRunJob, notifier=None) -> RunDueJobsService:
    return RunDueJobsService(jobs, run_job, late_after=timedelta(minutes=15), notifier=notifier)


def test_a_job_runs_at_its_time_and_once():
    """
    Checks: a job due at 06:00 doesn't run on the first pass nor a second before, runs at 06:00, and not
    again on the next pass. Every pass says when the next run is.

    If it fails: jobs would run when the server starts, twice, or never; or the server would sleep past one.
    """
    run_job = RecordingRunJob()
    service = server(MemoryJobs(job("daily")), run_job)

    assert service.execute(NOON) == SIX
    service.execute(SIX - timedelta(seconds=1))
    assert run_job.ran == []
    assert service.execute(SIX) == SIX + timedelta(days=1)
    service.execute(SIX + timedelta(minutes=1))
    assert run_job.ran == ["daily"]


def test_after_several_missed_runs_only_the_last_one_runs():
    """
    Checks: when three runs have gone by since the last pass, the job runs once, and the next is the first
    one still to come.

    If it fails: after the machine sleeps for a night, a job every 5 minutes would run a hundred times in a row.
    """
    run_job = RecordingRunJob()
    service = server(MemoryJobs(job("often", "0 * * * *")), run_job)
    service.execute(NOON)

    assert service.execute(NOON + timedelta(hours=3, minutes=10)) == NOON + timedelta(hours=4)
    assert run_job.ran == ["often"]


def test_the_jobs_due_run_in_the_order_of_their_times():
    """
    Checks: of two jobs due in the same pass, the one that was due first runs first, whatever their names.

    If it fails: a job that reads what an earlier one leaves would run before it.
    """
    run_job = RecordingRunJob()
    service = server(MemoryJobs(job("a", "30 6 * * *"), job("b", "0 6 * * *")), run_job)
    service.execute(NOON)
    service.execute(SIX + timedelta(hours=1))

    assert run_job.ran == ["b", "a"]


def test_only_enabled_jobs_with_a_schedule_are_served():
    """
    Checks: a disabled job and one without schedule don't run, and with no other there is no next run.

    If it fails: a job turned off would keep running, or one meant to be run by hand would run by itself.
    """
    run_job = RecordingRunJob()
    service = server(MemoryJobs(job("off", enabled=False), job("by_hand", cron=None)), run_job)

    assert service.execute(NOON) is None
    assert service.execute(SIX) is None
    assert run_job.ran == []


def test_the_jobs_named_are_served_even_if_disabled():
    """
    Checks: with a list of names, only those jobs are served, a disabled one included. A name with no job
    is ignored.

    If it fails: `serve <job>` would serve the wrong jobs, or a mistyped name would stop the server.
    """
    run_job = RecordingRunJob()
    service = server(MemoryJobs(job("off", enabled=False), job("on")), run_job)
    service.execute(NOON, ["off", "missing"])
    service.execute(SIX, ["off", "missing"])

    assert run_job.ran == ["off"]


def test_changes_in_the_jobs_apply_without_restarting():
    """
    Checks: between passes, a job whose cron changes is planned again, one that is disabled stops running,
    and a new one is planned.

    If it fails: every change in a job would need a restart of the server.
    """
    jobs, run_job = MemoryJobs(job("moved"), job("dropped")), RecordingRunJob()
    service = server(jobs, run_job)
    service.execute(NOON)

    jobs.save(job("moved", "0 18 * * *"))
    jobs.save(replace(job("dropped"), enabled=False))
    jobs.save(job("added", "0 20 * * *"))

    assert service.execute(NOON + timedelta(minutes=1)) == NOON + timedelta(hours=6)
    service.execute(NOON + timedelta(hours=9))
    assert run_job.ran == ["moved", "added"]


def test_a_failed_job_is_notified_and_the_rest_run():
    """
    Checks: a job that fails is notified with its name, when it was due and its error, the next one still
    runs, and the failed one is planned again.

    If it fails: one broken job would stop the others, or fail without anyone knowing.
    """
    run_job, notifier = RecordingRunJob(broken=("a",)), RecordingNotifier()
    service = server(MemoryJobs(job("a"), job("b")), run_job, notifier)
    service.execute(NOON)

    assert service.execute(SIX) == SIX + timedelta(days=1)
    assert run_job.ran == ["a", "b"]
    [(name, scheduled, error)] = notifier.failures
    assert (name, scheduled) == ("a", SIX)
    assert "a is broken" in error


@pytest.mark.parametrize("notifier", [None, RecordingNotifier(error=OSError("no network"))], ids=["none", "broken"])
def test_the_server_goes_on_without_a_working_notifier(notifier):
    """
    Checks: with no notifier, or one that fails itself (the test id says which), a failed job doesn't stop
    the pass.

    If it fails: an e-mail server that is down would take Hermes down with it.
    """
    run_job = RecordingRunJob(broken=("a",))
    service = server(MemoryJobs(job("a"), job("b")), run_job, notifier)
    service.execute(NOON)
    service.execute(SIX)

    assert run_job.ran == ["a", "b"]


def test_a_disabled_job_that_cannot_be_read_is_ignored():
    """
    Checks: an invalid job that is disabled doesn't stop the others.

    If it fails: an unfinished job, turned off until its variables exist, would stop every other job.
    """
    jobs, run_job = MemoryJobs(job("good")), RecordingRunJob()
    jobs.jobs["draft"] = InvalidJobError("draft", enabled=False)
    service = server(jobs, run_job)
    service.execute(NOON)
    service.execute(SIX)

    assert run_job.ran == ["good"]


@pytest.mark.parametrize("enabled, names", [(True, None), (False, ["draft"])], ids=["enabled", "named"])
def test_an_invalid_job_that_should_be_served_fails_the_pass(enabled, names):
    """
    Checks: an invalid job that is enabled, or that was named in `serve` (the test id says which), fails the
    pass with its InvalidJobError.

    If it fails: a job that should run every day would stop running with only a line in the log.
    """
    jobs = MemoryJobs(job("good"))
    jobs.jobs["draft"] = InvalidJobError("draft", enabled=enabled)

    with pytest.raises(InvalidJobError):
        server(jobs, RecordingRunJob()).execute(NOON, names)
