"""Tests of the command line: run and serve."""

import signal
from datetime import datetime, timedelta, timezone

import pytest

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


@pytest.mark.parametrize(
    "arguments, jobs, extractions",
    [
        pytest.param([], [], [()], id="everything"),
        pytest.param(["shop"], [], [("shop",)], id="extraction"),
        pytest.param(["shop/sales"], [("shop", "sales")], [], id="job"),
    ],
)
def test_run_runs_what_it_is_asked(arguments, jobs, extractions):
    """
    Checks: `run` runs every enabled extraction, `run <extraction>` that one, and `run <extraction>/<job>` only
    that job (the test id says which), and exits with 0.

    If it fails: running one job by hand would launch its whole extraction, or the other way round.
    """
    run_job, run_extraction = Services(), Services()

    assert app.main(["run", *arguments], run_job, run_extraction, Passes(), 1) == 0
    assert (run_job.ran, run_extraction.ran) == (jobs, extractions)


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
    assert app.main(["run", *arguments], Services(error), Services(error), Passes(), 1) == 1


def test_run_says_why_it_went_wrong(capsys, caplog):
    """
    Checks: a name that doesn't exist is told in one line, and a job that fails with its whole error, also a
    KeyError, which is a kind of LookupError as the one of a missing name.

    If it fails: running a job by hand to see why it fails wouldn't say why.
    """
    app.main(["run", "shop/saels"], Services(NotFoundError("no such job")), Services(), Passes(), 1)
    assert capsys.readouterr().err.strip() == "no such job"

    app.main(["run", "shop/sales"], Services(KeyError("price")), Services(), Passes(), 1)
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

    assert app.main(["serve", *arguments], Services(), Services(), passes, 0.01) == 0
    assert passes.names == [names] * 3


def test_serve_does_not_take_a_job(capsys):
    """
    Checks: `serve <extraction>/<job>` ends at once with an error that says that it takes extractions.

    If it fails: the server would start, find no extraction with that name, and run nothing.
    """
    passes = Passes()

    with pytest.raises(SystemExit) as error:
        app.main(["serve", "shop/sales"], Services(), Services(), passes, 1)

    assert error.value.code != 0
    assert "extractions" in capsys.readouterr().err
    assert passes.names == []


def test_serve_sleeps_at_most_the_time_given():
    """
    Checks: with the next run a day away, the server makes another pass after `wakeup_seconds`.

    If it fails: an extraction added to the folder wouldn't be seen until the next run of the others.
    """
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    started = datetime.now()

    app.main(["serve"], Services(), Services(), Passes(tomorrow, None), 0.01)

    assert datetime.now() - started < timedelta(seconds=5)
