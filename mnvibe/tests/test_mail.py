"""Every email goes through the worker's queue, and one the mail server turns away for now is queued again later."""

import base64
import datetime
import smtplib

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone

from mnvibe.core import mail as queue


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="mnvibe.core.mail.QueuedBackend",
                   EMAIL_DELIVERY_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_sending_queues_and_the_worker_sends_it_as_built(monkeypatch, django_capture_on_commit_callbacks):
    queued = []
    task = queue.deliver
    monkeypatch.setattr(queue, "deliver", type("Queue", (), {"enqueue": lambda self, *args: queued.append(args)})())
    message = mail.EmailMultiAlternatives("Hello", "Plain words", "mnVibe <noreply@example.com>", ["fan@example.com"],
                                          headers={"List-Unsubscribe": "<https://example.com/off>"})
    message.attach_alternative("<p>Rich words</p>", "text/html")
    with django_capture_on_commit_callbacks(execute=True):
        assert message.send() == 1
    assert mail.outbox == [] and len(queued) == 1  # only queued
    raw, sender, to, attempt, email_id = queued[0]
    task.call(raw, sender, to, attempt, email_id)
    (sent,) = mail.outbox
    assert sent.recipients() == ["fan@example.com"] and sent.from_email == "mnVibe <noreply@example.com>"
    assert sent.message().as_bytes() == base64.b64decode(raw)
    built = sent.message()
    assert built["Subject"] == "Hello" and built["List-Unsubscribe"] == "<https://example.com/off>"
    assert built.is_multipart()


@pytest.mark.django_db
def test_turned_away_for_now_is_queued_again_later(monkeypatch):
    queued = []
    task = queue.deliver
    monkeypatch.setattr(queue, "deliver", type("Queue", (), {"using": lambda self, **kw: type("Later", (), {
        "enqueue": lambda self, *args: queued.append((kw["run_after"], args))})()})())

    class Busy:
        def send_messages(self, messages):
            raise smtplib.SMTPDataError(421, b"4.7.0 Try again later")
    monkeypatch.setattr(queue, "get_connection", lambda backend: Busy())
    raw = base64.b64encode(b"Subject: Hi\r\n\r\nWords\r\n").decode()
    task.call(raw, "noreply@example.com", ["fan@example.com"])
    (when, args), = queued
    assert args[3] == 1 and when > timezone.now() + datetime.timedelta(minutes=4)
    with pytest.raises(smtplib.SMTPDataError):  # out of tries: the task fails
        task.call(raw, "noreply@example.com", ["fan@example.com"], len(queue.RETRY_MINUTES))


def test_only_for_now_errors_are_tried_again():
    assert queue.temporary(smtplib.SMTPDataError(421, b"4.7.0 Try again later"))
    assert queue.temporary(smtplib.SMTPDataError(550, b"5.4.5 Daily user sending limit exceeded"))
    assert queue.temporary(ConnectionRefusedError())
    assert not queue.temporary(smtplib.SMTPRecipientsRefused({"x@example.com": (550, b"5.1.1 No such user")}))
    assert not queue.temporary(smtplib.SMTPAuthenticationError(535, b"Bad password"))
