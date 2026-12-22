"""Every email the site sends goes through the worker's queue (settings.EMAIL_BACKEND is QueuedBackend): sending only
queues it, and the worker hands it to the real mail server (settings.EMAIL_DELIVERY_BACKEND, from EMAIL_URL). One the
server turns away for now is queued again after the next of RETRY_MINUTES; after the last, the task fails, and the
error goes to GlitchTip."""

import base64
import datetime
import email
import email.message
import smtplib

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.message import sanitize_address
from django.db import transaction
from django.utils import timezone
from django_tasks import task

#: Minutes to wait before each new try when the mail server says "not now".
RETRY_MINUTES = [5, 30, 120, 360, 1440]


def temporary(error: Exception) -> bool:
    """Whether the mail server turned the email away only for now: it couldn't be reached, it answered with a 4xx
    code, or it's Gmail's sending limit (550 5.4.5, lifted within 24 hours)."""
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return all(code < 500 for code, _ in error.recipients.values())
    if isinstance(error, smtplib.SMTPResponseException):
        text = error.smtp_error.decode(errors="replace") if isinstance(error.smtp_error, bytes) else str(error.smtp_error)
        return error.smtp_code < 500 or "5.4.5" in text
    return isinstance(error, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError))


class _Parsed(email.message.Message):
    """The queued email as it was built, given back byte for byte."""

    raw = b""

    def as_bytes(self, *args, **kwargs):
        return self.raw


class Queued:
    """A queued email in the shape Django's mail backends send: who it's from, who it's to, and the message."""

    encoding = None

    def __init__(self, raw: bytes, sender: str, to: list[str]):
        self.raw, self.from_email, self.to = raw, sender, to

    def recipients(self):
        return self.to

    def message(self):
        parsed = email.message_from_bytes(self.raw, _class=_Parsed)
        parsed.raw = self.raw
        return parsed


class QueuedBackend(BaseEmailBackend):
    """Queues each email for the worker instead of sending it (once the database work it's part of is saved)."""

    def send_messages(self, messages):
        count = 0
        for message in messages:
            to = message.recipients()
            if not to:
                continue
            raw = base64.b64encode(message.message().as_bytes(linesep="\r\n")).decode()
            sender = sanitize_address(message.from_email, message.encoding or settings.DEFAULT_CHARSET)
            transaction.on_commit(lambda r=raw, s=sender, t=to: deliver.enqueue(r, s, t))
            count += 1
        return count


@task()
def deliver(raw: str, sender: str, to: list[str], attempt: int = 0) -> None:
    """Hands one queued email to the real mail server; turned away for now, it's queued again for later."""
    try:
        get_connection(settings.EMAIL_DELIVERY_BACKEND).send_messages([Queued(base64.b64decode(raw), sender, to)])
    except Exception as error:
        if attempt >= len(RETRY_MINUTES) or not temporary(error):
            raise
        later = timezone.now() + datetime.timedelta(minutes=RETRY_MINUTES[attempt])
        deliver.using(run_after=later).enqueue(raw, sender, to, attempt + 1)
