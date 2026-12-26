import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage

from application.ports.notifier import Notifier


class EmailNotifier(Notifier):
    """Sends an e-mail to `to` through an SMTP server, as `user`, who is also the sender. Port 465 uses
    implicit TLS; any other, STARTTLS (587 is the usual one).
    """

    def __init__(self, host: str, port: int, user: str, password: str, to: str) -> None:
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._to = to

    def notify_failure(self, extraction: str, error: str, scheduled: datetime | None = None) -> None:
        due = "" if scheduled is None else f" (it was due at {scheduled})"
        message = EmailMessage()
        message["From"] = self._user
        message["To"] = self._to
        message["Subject"] = f"Hermes: the extraction {extraction} failed"
        message.set_content(f"The extraction {extraction} failed{due}.\n\nError:\n{error}")
        self._send(message)

    def _send(self, message: EmailMessage) -> None:
        context = ssl.create_default_context()
        if self._port == 465:
            with smtplib.SMTP_SSL(self._host, self._port, context=context, timeout=30) as smtp:
                smtp.login(self._user, self._password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(self._host, self._port, timeout=30) as smtp:
                smtp.starttls(context=context)
                smtp.login(self._user, self._password)
                smtp.send_message(message)
