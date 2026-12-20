"""Tests of the command line: run and serve."""

import signal
from datetime import datetime, timedelta, timezone

import pytest

from infrastructure.cli.app import main


class RunJob:
    def __init__(self, error: Exception | None = None) -> None:
        self.ran, self._error = [], error

    def execute(self, name: str) -> None:
        self.ran.append(name)
        if self._error is not None:
            raise self._error


class Passes:
    """Stands in for RunDueJobsService: each pass does what the next of `steps` says, and the last one asks
    the server to stop, as docker stop does."""

    def __init__(self, *steps) -> None:
        self._steps = list(steps)
        self.names = []

    def execute(self, now: datetime, names: list[str] | None = None) -> datetime | None:
        self.names.append(names)
        step = self._steps.pop(0)
        if not self._steps:
            signal.raise_signal(signal.SIGTERM)
        if isinstance(step, Exception):
            raise step
        return step


@pytest.fixture(autouse=True)
def restore_signals():
    names = [name for name in ("SIGINT", "SIGTERM", "SIGBREAK") if hasattr(signal, name)]
    handlers = {name: signal.getsignal(getattr(signal, name)) for name in names}
    yield
    for name, handler in handlers.items():
        signal.signal(getattr(signal, name), handler)


@pytest.mark.parametrize("error, code", [(None, 0), (LookupError("no such job"), 1)], ids=["ok", "missing"])
def test_run_runs_the_job_and_says_how_it_went(error, code, capsys):
    """
    Checks: `run <job>` runs that job and exits with 0, or with 1 and the reason when it doesn't exist.

    If it fails: whoever calls Hermes from a script couldn't tell a mistyped job from one that ran.
    """
    run_job = RunJob(error)

    assert main(["run", "sales"], run_job, Passes(), 1) == code
    assert run_job.ran == ["sales"]
    assert ("no such job" in capsys.readouterr().err) == (error is not None)


def test_a_job_that_fails_on_run_shows_its_error():
    """
    Checks: the error of a job that fails comes out of `run` as it is.

    If it fails: running a job by hand to see why it fails wouldn't say why.
    """
    with pytest.raises(OSError, match="disk full"):
        main(["run", "sales"], RunJob(OSError("disk full")), Passes(), 1)


@pytest.mark.parametrize("arguments, names", [([], None), (["a", "b"], ["a", "b"])], ids=["all", "named"])
def test_serve_goes_on_until_it_is_stopped(arguments, names):
    """
    Checks: `serve` makes a pass after another, with the jobs named or None for all of them, goes on after
    a pass that fails, and ends with 0 when it is asked to stop (SIGTERM).

    If it fails: an invalid job would stop the server for good, or docker stop would have to kill it.
    """
    already = datetime.now(timezone.utc) - timedelta(seconds=1)
    passes = Passes(already, ValueError("invalid job"), None)

    assert main(["serve", *arguments], RunJob(), passes, 0.01) == 0
    assert passes.names == [names] * 3


def test_serve_sleeps_at_most_the_time_given():
    """
    Checks: with the next run a day away, the server makes another pass after `wakeup_seconds`.

    If it fails: a job added to the folder wouldn't be seen until the next run of the others.
    """
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    started = datetime.now()

    main(["serve"], RunJob(), Passes(tomorrow, None), 0.01)

    assert datetime.now() - started < timedelta(seconds=5)
