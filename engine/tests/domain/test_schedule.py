"""Tests of Schedule: when a job runs in server mode."""

from datetime import datetime, timezone

import pytest

from domain.schedule import Schedule


def utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=timezone.utc)


def test_the_next_run_is_strictly_after():
    """
    Checks: from 06:00 sharp, the next run of "0 6 * * *" is that of the next day, not that same moment.

    If it fails: the server would run a job again and again in the same minute.
    """
    assert Schedule("0 6 * * *", "UTC").next_run(utc(2026, 3, 10, 6)) == utc(2026, 3, 11, 6)


@pytest.mark.parametrize(
    "after, expected",
    [
        pytest.param(utc(2026, 1, 10, 12), utc(2026, 1, 11, 5), id="winter"),
        pytest.param(utc(2026, 7, 10, 12), utc(2026, 7, 11, 4), id="summer"),
    ],
)
def test_the_cron_is_read_in_its_timezone(after, expected):
    """
    Checks: 06:00 in Madrid is 05:00 UTC in winter and 04:00 UTC in summer (the test id says which).

    If it fails: the jobs with a timezone would run an hour or two off, or move with daylight saving time.
    """
    assert Schedule("0 6 * * *", "Europe/Madrid").next_run(after) == expected


def test_without_a_timezone_it_is_the_local_time():
    """
    Checks: without a timezone, the next run of "0 6 * * *" is at 06:00 of this machine's clock, and
    says its timezone.

    If it fails: the jobs that don't say a timezone would run at another hour than the machine's.
    """
    run = Schedule("0 6 * * *").next_run(utc(2026, 3, 10, 12))

    assert run.tzinfo is not None
    assert (run.astimezone().hour, run.astimezone().minute) == (6, 0)


@pytest.mark.parametrize("arguments", [("every day",), ("0 25 * * *",), ("0 6 * * *", "Europe/Nowhere")])
def test_rejects_a_wrong_cron_or_timezone(arguments):
    """
    Checks: a cron that isn't one, one with an impossible hour and a timezone that doesn't exist (the
    test id says which) fail when the schedule is built.

    If it fails: a mistyped job would be accepted, and would never run or would break the server later.
    """
    with pytest.raises((ValueError, KeyError)):
        Schedule(*arguments)
