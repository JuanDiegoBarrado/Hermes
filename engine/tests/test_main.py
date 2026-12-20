"""Tests of main.py: what Hermes takes from the environment when it starts."""

import pytest

import main

SMTP = {"ALERT_EMAIL": "jd@example.com", "SMTP_HOST": "smtp.example.com", "SMTP_USER": "u", "SMTP_PASSWORD": "p"}


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in (*SMTP, "SMTP_PORT", "HERMES_WAKEUP_SECONDS"):
        monkeypatch.delenv(name, raising=False)


def test_reads_how_often_to_wake_up(monkeypatch):
    """
    Checks: HERMES_WAKEUP_SECONDS is read as a number, and is 900 when it isn't set.

    If it fails: the server would look at its jobs at another pace than the one configured.
    """
    assert main.wakeup_seconds() == 900
    monkeypatch.setenv("HERMES_WAKEUP_SECONDS", "0.5")
    assert main.wakeup_seconds() == 0.5


@pytest.mark.parametrize("value", ["0", "-1", "soon", ""])
def test_rejects_a_wakeup_that_is_not_a_positive_number(monkeypatch, value):
    """
    Checks: zero, a negative number, text and an empty value fail with a ValueError.

    If it fails: the server would loop without a rest, using a whole CPU.
    """
    monkeypatch.setenv("HERMES_WAKEUP_SECONDS", value)

    with pytest.raises(ValueError):
        main.wakeup_seconds()


def test_there_are_e_mails_only_with_everything_set(monkeypatch):
    """
    Checks: there is a notifier when every variable of the e-mail but SMTP_PORT is set, and none when one
    is missing or empty.

    If it fails: every failure would try to send an e-mail it can't, or none would be sent.
    """
    assert main.build_notifier() is None
    for name, value in SMTP.items():
        monkeypatch.setenv(name, value)
    assert main.build_notifier() is not None
    monkeypatch.setenv("SMTP_HOST", "")
    assert main.build_notifier() is None
