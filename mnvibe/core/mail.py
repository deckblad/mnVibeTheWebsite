"""Every email the site sends goes through the worker's queue (settings.EMAIL_BACKEND is QueuedBackend): sending only
queues it, and the worker hands it to the real mail server (settings.EMAIL_DELIVERY_BACKEND, from EMAIL_URL). One the
server turns away for now is queued again after the next of RETRY_MINUTES; after the last, the task fails, and the
error goes to GlitchTip.

Each email is also logged as a SentEmail (the back office's Emails list): its kind, subject, recipients and how
sending went. The kind comes from the KIND_HEADER the sender sets (notifications, My Feed); anything without one,
such as allauth's sign-in and password emails, is an account email. The header itself isn't sent."""

import base64
import datetime
import email
import email.message
import logging
import smtplib

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.message import sanitize_address
from django.db import transaction
from django.utils import timezone
from django_tasks import task

log = logging.getLogger(__name__)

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


#: Set by the code sending an email to say what kind it is (SentEmail.Kind); taken off before it's sent.
KIND_HEADER = "X-Mnvibe-Kind"


def _log(message, to: list[str]):
    """The SentEmail row for a message about to be queued (None if it couldn't be made: logging never stops mail)."""
    from .models import SentEmail

    kind = message.extra_headers.pop(KIND_HEADER, SentEmail.Kind.ACCOUNT)
    try:
        with transaction.atomic():  # a failure here can't spoil the work the email is part of
            return SentEmail.objects.create(kind=kind, subject=str(message.subject or "")[:300],
                                            recipients=list(to))
    except Exception:
        log.exception("couldn't log an email")
        return None


def _update(email_id, **fields) -> None:
    from .models import SentEmail

    if email_id:
        try:
            SentEmail.objects.filter(pk=email_id).update(**fields)
        except Exception:
            log.exception("couldn't update email %s", email_id)


class QueuedBackend(BaseEmailBackend):
    """Queues each email for the worker instead of sending it (once the database work it's part of is saved)."""

    def send_messages(self, messages):
        count = 0
        for message in messages:
            to = message.recipients()
            if not to:
                continue
            row = _log(message, to)
            email_id = row.pk if row else None
            raw = base64.b64encode(message.message().as_bytes(linesep="\r\n")).decode()
            sender = sanitize_address(message.from_email, message.encoding or settings.DEFAULT_CHARSET)
            transaction.on_commit(lambda r=raw, s=sender, t=to, e=email_id: deliver.enqueue(r, s, t, 0, e))
            count += 1
        return count


@task()
def deliver(raw: str, sender: str, to: list[str], attempt: int = 0, email_id: int | None = None) -> None:
    """Hands one queued email to the real mail server; turned away for now, it's queued again for later."""
    try:
        get_connection(settings.EMAIL_DELIVERY_BACKEND).send_messages([Queued(base64.b64decode(raw), sender, to)])
    except Exception as error:
        message = f"{type(error).__name__}: {error}"[:2000]
        if attempt >= len(RETRY_MINUTES) or not temporary(error):
            _update(email_id, state="failed", tries=attempt + 1, error=message)
            raise
        _update(email_id, state="retrying", tries=attempt + 1, error=message)
        later = timezone.now() + datetime.timedelta(minutes=RETRY_MINUTES[attempt])
        deliver.using(run_after=later).enqueue(raw, sender, to, attempt + 1, email_id)
        return
    _update(email_id, state="sent", tries=attempt + 1, sent_at=timezone.now())
