"""Tests of RunDueExtractionsService: one pass of the server mode."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from doubles import MemoryExtractions, RecordingNotifier, RecordingRunLog

from application.ports.repositories.extraction_repository import InvalidExtractionError
from application.services.run_due_extractions_service import RunDueExtractionsService
from application.services.run_extraction_service import JobsFailedError
from domain import Extraction, Schedule

NOON = datetime(2026, 3, 10, 12, tzinfo=timezone.utc)
SIX = datetime(2026, 3, 11, 6, tzinfo=timezone.utc)


class RecordingRunExtraction:
    """Stands in for RunExtractionService: writes down the extractions run, and fails those in `errors`."""

    def __init__(self, **errors: Exception) -> None:
        self.ran: list[str] = []
        self._errors = errors

    def execute(self, name: str) -> None:
        self.ran.append(name)
        if name in self._errors:
            raise self._errors[name]


def extraction(name: str, cron: str | None = "0 6 * * *", enabled: bool = True) -> Extraction:
    return Extraction(name, ("job",), None if cron is None else Schedule(cron, "UTC"), enabled)


def server(
    extractions: MemoryExtractions, run_extraction: RecordingRunExtraction, notifier=None, run_log=None
) -> RunDueExtractionsService:
    return RunDueExtractionsService(
        extractions, run_extraction, run_log or RecordingRunLog(), late_after=timedelta(minutes=15), notifier=notifier
    )


def test_an_extraction_runs_at_its_time_and_once():
    """
    Checks: an extraction due at 06:00 doesn't run on the first pass nor a second before, runs at 06:00, and
    not again on the next pass. Every pass says when the next run is.

    If it fails: extractions would run when the server starts, twice, or never; or the server would sleep past
    one.
    """
    run_extraction = RecordingRunExtraction()
    service = server(MemoryExtractions(extraction("daily")), run_extraction)

    assert service.execute(NOON) == SIX
    service.execute(SIX - timedelta(seconds=1))
    assert run_extraction.ran == []
    assert service.execute(SIX) == SIX + timedelta(days=1)
    service.execute(SIX + timedelta(minutes=1))
    assert run_extraction.ran == ["daily"]


def test_after_several_missed_runs_only_the_last_one_runs():
    """
    Checks: when three runs have gone by since the last pass, the extraction runs once, and the next is the
    first one still to come.

    If it fails: after the machine sleeps for a night, an extraction every 5 minutes would run a hundred times
    in a row.
    """
    run_extraction = RecordingRunExtraction()
    service = server(MemoryExtractions(extraction("often", "0 * * * *")), run_extraction)
    service.execute(NOON)

    assert service.execute(NOON + timedelta(hours=3, minutes=10)) == NOON + timedelta(hours=4)
    assert run_extraction.ran == ["often"]


def test_the_extractions_due_run_in_the_order_of_their_times():
    """
    Checks: of two extractions due in the same pass, the one that was due first runs first, whatever their
    names.

    If it fails: an extraction would be delayed by another that was due after it.
    """
    run_extraction = RecordingRunExtraction()
    service = server(MemoryExtractions(extraction("a", "30 6 * * *"), extraction("b")), run_extraction)
    service.execute(NOON)
    service.execute(SIX + timedelta(hours=1))

    assert run_extraction.ran == ["b", "a"]


def test_only_enabled_extractions_with_a_schedule_are_served():
    """
    Checks: a disabled extraction and one without schedule don't run, and with no other there is no next run.

    If it fails: an extraction turned off would keep running, or one meant to be run by hand would run by
    itself.
    """
    run_extraction = RecordingRunExtraction()
    service = server(
        MemoryExtractions(extraction("off", enabled=False), extraction("by_hand", cron=None)), run_extraction
    )

    assert service.execute(NOON) is None
    assert service.execute(SIX) is None
    assert run_extraction.ran == []


def test_the_extractions_named_are_served_even_if_disabled():
    """
    Checks: with a list of names, only those extractions are served, a disabled one included. A name with no
    extraction is ignored.

    If it fails: `serve <extraction>` would serve the wrong ones, or a mistyped name would stop the server.
    """
    run_extraction = RecordingRunExtraction()
    service = server(MemoryExtractions(extraction("off", enabled=False), extraction("on")), run_extraction)
    service.execute(NOON, ["off", "missing"])
    service.execute(SIX, ["off", "missing"])

    assert run_extraction.ran == ["off"]


def test_changes_in_the_extractions_apply_without_restarting():
    """
    Checks: between passes, an extraction whose cron changes is planned again, one that is disabled stops
    running, and a new one is planned.

    If it fails: every change in an extraction would need a restart of the server.
    """
    extractions = MemoryExtractions(extraction("moved"), extraction("dropped"))
    run_extraction = RecordingRunExtraction()
    service = server(extractions, run_extraction)
    service.execute(NOON)

    extractions.save(extraction("moved", "0 18 * * *"))
    extractions.save(replace(extraction("dropped"), enabled=False))
    extractions.save(extraction("added", "0 20 * * *"))

    assert service.execute(NOON + timedelta(minutes=1)) == NOON + timedelta(hours=6)
    service.execute(NOON + timedelta(hours=9))
    assert run_extraction.ran == ["moved", "added"]


@pytest.mark.parametrize(
    "error, told",
    [
        (JobsFailedError("a", 3, {"x": "disk full", "y": "no network"}), ["disk full", "no network"]),
        (RuntimeError("a is broken"), ["a is broken"]),
    ],
    ids=["jobs", "itself"],
)
def test_a_failed_extraction_is_notified_once_and_the_rest_run(error, told):
    """
    Checks: an extraction that fails, because of two of its jobs or by itself (the test id says which), is
    notified once, with its name, when it was due and every error. The next one still runs, and the failed one
    is planned again.

    If it fails: one broken extraction would stop the others, fail without anyone knowing, or send an e-mail
    for each of its jobs.
    """
    run_extraction, notifier = RecordingRunExtraction(a=error), RecordingNotifier()
    service = server(MemoryExtractions(extraction("a"), extraction("b")), run_extraction, notifier)
    service.execute(NOON)

    assert service.execute(SIX) == SIX + timedelta(days=1)
    assert run_extraction.ran == ["a", "b"]
    [(name, text, scheduled)] = notifier.failures
    assert (name, scheduled) == ("a", SIX)
    assert all(expected in text for expected in told)


@pytest.mark.parametrize("notifier", [None, RecordingNotifier(error=OSError("no network"))], ids=["none", "broken"])
def test_the_server_goes_on_without_a_working_notifier(notifier):
    """
    Checks: with no notifier, or one that fails itself (the test id says which), a failed extraction doesn't
    stop the pass.

    If it fails: an e-mail server that is down would take Hermes down with it.
    """
    run_extraction = RecordingRunExtraction(a=RuntimeError("a is broken"))
    service = server(MemoryExtractions(extraction("a"), extraction("b")), run_extraction, notifier)
    service.execute(NOON)
    service.execute(SIX)

    assert run_extraction.ran == ["a", "b"]


@pytest.mark.parametrize("names", [None, ["draft", "good"]], ids=["all", "named"])
def test_an_invalid_extraction_is_notified_once_and_the_rest_run(names):
    """
    Checks: an extraction that can't be read doesn't stop the others, whether or not they are named (the test
    id says which). On the first pass, but not on the next ones, it leaves a log and is notified with its error
    and no time.

    If it fails: one wrong file would leave everything else without running, nobody would know that the
    extraction doesn't run, or an e-mail and a log would come every 15 minutes.
    """
    extractions, run_extraction = MemoryExtractions(extraction("good")), RecordingRunExtraction()
    extractions.extractions["draft"] = InvalidExtractionError("wrong cron")
    notifier, run_log = RecordingNotifier(), RecordingRunLog()
    service = server(extractions, run_extraction, notifier, run_log)
    service.execute(NOON, names)
    service.execute(SIX, names)

    assert run_extraction.ran == ["good"]
    assert notifier.failures == [("draft", "wrong cron", None)]
    assert run_log.executions == [("draft", None)]


def test_an_invalid_extraction_is_notified_again_if_its_error_changes():
    """
    Checks: an extraction that can't be read is notified again when it is wrong in another way, and also when
    it is wrong as before after having been right. Once it is right, it is planned.

    If it fails: whoever corrects a file halfway would think it is right, as no other e-mail comes.
    """
    extractions, run_extraction = MemoryExtractions(), RecordingRunExtraction()
    notifier = RecordingNotifier()
    service = server(extractions, run_extraction, notifier)

    for state in ("wrong cron", "wrong zone", None, "wrong zone"):
        extractions.extractions["draft"] = extraction("draft") if state is None else InvalidExtractionError(state)
        assert service.execute(NOON) == (SIX if state is None else None)

    assert [error for _, error, _ in notifier.failures] == ["wrong cron", "wrong zone", "wrong zone"]
