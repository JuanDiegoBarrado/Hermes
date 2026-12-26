"""Tests of EmailNotifier: the e-mail sent when an extraction fails."""

from datetime import datetime, timezone

import pytest

from infrastructure.adapters.notifiers import email_notifier
from infrastructure.adapters.notifiers.email_notifier import EmailNotifier


@pytest.fixture
def smtp(monkeypatch):
    """What is done with each kind of connection, in order."""
    done = []

    def connection(kind: str):
        class Connection:
            def __init__(self, host, port, **_):
                done.append((kind, host, port))

            def __enter__(self):
                return self

            def __exit__(self, *_): ...

            def starttls(self, context):
                done.append("starttls")

            def login(self, user, password):
                done.append(("login", user, password))

            def send_message(self, message):
                done.append(message)

        return Connection

    monkeypatch.setattr(email_notifier.smtplib, "SMTP", connection("plain"))
    monkeypatch.setattr(email_notifier.smtplib, "SMTP_SSL", connection("tls"))
    return done


@pytest.mark.parametrize(
    "port, opening",
    [(465, [("tls", "smtp.example.com", 465)]), (587, [("plain", "smtp.example.com", 587), "starttls"])],
    ids=["465", "587"],
)
def test_sends_the_failure_over_an_encrypted_connection(smtp, port, opening):
    """
    Checks: port 465 opens with TLS and any other turns it on (STARTTLS) before logging in, and the e-mail
    goes from the user to whoever is alerted, with the extraction in its subject and the error in its text.

    If it fails: the password would travel in the clear, or a failure would reach nobody.
    """
    notifier = EmailNotifier("smtp.example.com", port, "hermes@example.com", "secret", "jd@example.com")

    notifier.notify_failure("shop", "KeyError: 'price'", datetime(2026, 3, 10, 6, tzinfo=timezone.utc))

    *before, message = smtp
    assert before == [*opening, ("login", "hermes@example.com", "secret")]
    assert (message["From"], message["To"]) == ("hermes@example.com", "jd@example.com")
    assert "shop" in message["Subject"]
    assert "2026-03-10 06:00" in message.get_content()
    assert "KeyError: 'price'" in message.get_content()


def test_a_failure_without_a_time_does_not_speak_of_it(smtp):
    """
    Checks: the e-mail of an extraction that can't be read, which has no time it was due at, says nothing of
    it.

    If it fails: the e-mail would say that it was due at None.
    """
    EmailNotifier("smtp.example.com", 587, "u", "p", "jd@example.com").notify_failure("shop", "wrong cron")

    text = smtp[-1].get_content()
    assert "wrong cron" in text
    assert "due" not in text and "None" not in text
