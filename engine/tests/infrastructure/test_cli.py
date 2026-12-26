"""Tests of the command line: run and serve."""

import signal
from datetime import datetime, timedelta, timezone

import pytest
from doubles import RecordingRunLog

from application.ports.repositories.extraction_repository import InvalidExtractionError
from application.ports.repositories.job_repository import InvalidJobError
from application.services.run_extraction_service import ExtractionsFailedError, JobsFailedError
from application.services.run_job_service import NotFoundError
from infrastructure.cli import app


class Services:
    """Stands in for RunJobService and RunExtractionService: writes down what is asked of them, and fails with
    `error` if there is one."""

    def __init__(self, error: Exception | None = None) -> None:
        self.ran, self._error = [], error

    def execute(self, *names: str) -> None:
        self.ran.append(names)
        if self._error is not None:
            raise self._error

    def execute_enabled(self) -> None:
        self.execute()


class Passes:
    """Stands in for RunDueExtractionsService: each pass does what the next of `steps` says, and the last one
    asks the server to stop, as docker stop does."""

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


def hermes(*arguments: str, run_job=None, run_extraction=None, passes=None, run_log=None, wakeup_seconds=1) -> int:
    """Runs that command line with the services given."""
    return app.main(
        app.parse(list(arguments)),
        run_job or Services(),
        run_extraction or Services(),
        passes or Passes(),
        run_log or RecordingRunLog(),
        wakeup_seconds,
    )


@pytest.mark.parametrize(
    "arguments, jobs, extractions, logs",
    [
        pytest.param([], [], [()], [], id="everything"),
        pytest.param(["shop"], [], [("shop",)], [], id="extraction"),
        pytest.param(["shop/sales"], [("shop", "sales")], [], [("shop", "sales")], id="job"),
    ],
)
def test_run_runs_what_it_is_asked(arguments, jobs, extractions, logs):
    """
    Checks: `run` runs every enabled extraction, `run <extraction>` that one, and `run <extraction>/<job>` only
    that job (the test id says which), and exits with 0. It opens the log of a single job, and leaves those of
    the extractions to their service.

    If it fails: running one job by hand would launch its whole extraction, or the other way round, or a run
    would leave no log, or two.
    """
    run_job, run_extraction, run_log = Services(), Services(), RecordingRunLog()

    assert hermes("run", *arguments, run_job=run_job, run_extraction=run_extraction, run_log=run_log) == 0
    assert (run_job.ran, run_extraction.ran) == (jobs, extractions)
    assert run_log.executions == logs


@pytest.mark.parametrize(
    "arguments, log",
    [(["run"], False), (["run", "shop", "--log"], True), (["serve"], True)],
    ids=["run", "run with --log", "serve"],
)
def test_the_log_goes_to_a_file_in_serve_and_when_asked(arguments, log):
    """
    Checks: the command says that the log goes to a file in `serve` and in `run --log`, and not in `run` (the
    test id says which).

    If it fails: a run by hand would show nothing, or the server would leave no file.
    """
    assert app.parse(arguments).log is log


@pytest.mark.parametrize(
    "arguments, error",
    [
        pytest.param(["shop/sales"], NotFoundError("no such job"), id="missing job"),
        pytest.param(["shop/sales"], InvalidJobError("no origin"), id="invalid job"),
        pytest.param(["shop/sales"], KeyError("price"), id="failed job"),
        pytest.param(["shop"], NotFoundError("no such extraction"), id="missing extraction"),
        pytest.param(["shop"], InvalidExtractionError("wrong cron"), id="invalid extraction"),
        pytest.param(["shop"], JobsFailedError("shop", 2, {"sales": "disk full"}), id="failed extraction"),
        pytest.param([], ExtractionsFailedError("1 extractions failed (shop)"), id="failed everything"),
    ],
)
def test_run_ends_with_1_when_something_goes_wrong(arguments, error):
    """
    Checks: `run` exits with 1 when what it is asked doesn't exist, can't be read or fails (the test id says
    which).

    If it fails: whoever calls Hermes from a script couldn't tell a failure, or a mistyped name, from a run that
    went well.
    """
    assert hermes("run", *arguments, run_job=Services(error), run_extraction=Services(error)) == 1


def test_run_says_why_it_went_wrong(capsys, caplog):
    """
    Checks: a name that doesn't exist, of an extraction or of a job, is told without a traceback, and a job that
    fails with its whole error, also a KeyError, which is a kind of LookupError as the one of a missing name.

    If it fails: running a job by hand to see why it fails wouldn't say why.
    """
    hermes("run", "shpo", run_extraction=Services(NotFoundError("no such extraction")))
    assert capsys.readouterr().err.strip() == "no such extraction"

    hermes("run", "shop/saels", run_job=Services(NotFoundError("no such job")))
    assert "no such job" in caplog.text and "Traceback" not in caplog.text

    hermes("run", "shop/sales", run_job=Services(KeyError("price")))
    assert "Traceback" in caplog.text and "KeyError: 'price'" in caplog.text


@pytest.mark.parametrize("arguments, names", [([], None), (["a", "b"], ["a", "b"])], ids=["all", "named"])
def test_serve_goes_on_until_it_is_stopped(arguments, names):
    """
    Checks: `serve` makes a pass after another, with the extractions named or None for all of them, goes on
    after a pass that fails, and ends with 0 when it is asked to stop (SIGTERM).

    If it fails: an unexpected error would stop the server for good, or docker stop would have to kill it.
    """
    already = datetime.now(timezone.utc) - timedelta(seconds=1)
    passes = Passes(already, OSError("cannot list the folder"), None)

    assert hermes("serve", *arguments, passes=passes, wakeup_seconds=0.01) == 0
    assert passes.names == [names] * 3


def test_serve_does_not_take_a_job(capsys):
    """
    Checks: `serve <extraction>/<job>` ends at once with an error that says that it takes extractions.

    If it fails: the server would start, find no extraction with that name, and run nothing.
    """
    with pytest.raises(SystemExit) as error:
        app.parse(["serve", "shop/sales"])

    assert error.value.code != 0
    assert "extractions" in capsys.readouterr().err


def test_serve_sleeps_at_most_the_time_given():
    """
    Checks: with the next run a day away, the server makes another pass after `wakeup_seconds`.

    If it fails: an extraction added to the folder wouldn't be seen until the next run of the others.
    """
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    started = datetime.now()

    hermes("serve", passes=Passes(tomorrow, None), wakeup_seconds=0.01)

    assert datetime.now() - started < timedelta(seconds=5)
