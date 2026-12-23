"""The back office's Site health: the lights, the email log, the scheduler's job runs, heartbeats, the daily storage
snapshot and its media growth warning (mnvibe/core/health.py)."""

import smtplib
from datetime import timedelta

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone

from mnvibe.accounts.models import Notifications
from mnvibe.core import health
from mnvibe.core import mail as queue
from mnvibe.core.management.commands import run_scheduler
from mnvibe.core.models import Heartbeat, JobRun, SentEmail, SiteSettings, StorageSnapshot

from .helpers import change_settings, member

pytestmark = pytest.mark.django_db

QUEUED = override_settings(EMAIL_BACKEND="mnvibe.core.mail.QueuedBackend",
                           EMAIL_DELIVERY_BACKEND="django.core.mail.backends.locmem.EmailBackend")


@QUEUED
def test_each_email_is_logged_with_its_kind_and_recipients(django_capture_on_commit_callbacks):
    from mnvibe.moderation.notify import send_email

    with django_capture_on_commit_callbacks(execute=True):
        mail.send_mail("Reset your password", "Words", "noreply@example.com", ["fan@example.com"])
        send_email.call("dj@example.com", "Published", "Words")
        mail.EmailMessage("Your week", "Words", "noreply@example.com", ["reader@example.com"],
                          headers={queue.KIND_HEADER: "my_feed"}).send()
    rows = {row.recipients[0]: row for row in SentEmail.objects.all()}
    assert {address: (row.kind, row.state, row.tries) for address, row in rows.items()} == {
        "fan@example.com": ("account", "sent", 1),
        "dj@example.com": ("notification", "sent", 1),
        "reader@example.com": ("my_feed", "sent", 1)}
    assert rows["fan@example.com"].subject == "Reset your password" and rows["fan@example.com"].sent_at
    assert all(queue.KIND_HEADER not in sent.message().as_string() for sent in mail.outbox)


def _deliver_with(monkeypatch, connection):
    """Run the deliver task once with ``connection`` as the mail server; retries are only collected."""
    retries = []
    task = queue.deliver
    monkeypatch.setattr(queue, "get_connection", lambda backend: connection)
    monkeypatch.setattr(queue, "deliver", type("Queue", (), {"using": lambda self, **kw: type("Later", (), {
        "enqueue": lambda self, *args: retries.append(args)})()})())
    return task, retries


class Busy:
    def send_messages(self, messages):
        raise smtplib.SMTPDataError(421, b"4.7.0 Try again later")


def test_an_email_turned_away_for_now_is_waiting_then_failed(monkeypatch):
    task, retries = _deliver_with(monkeypatch, Busy())
    row = SentEmail.objects.create(subject="Hi", recipients=["fan@example.com"])
    raw = "U3ViamVjdDogSGkNCg0KV29yZHMNCg=="
    task.call(raw, "noreply@example.com", ["fan@example.com"], 0, row.pk)
    row.refresh_from_db()
    assert (row.state, row.tries) == ("retrying", 1) and "Try again later" in row.error and len(retries) == 1
    with pytest.raises(smtplib.SMTPDataError):
        task.call(raw, "noreply@example.com", ["fan@example.com"], len(queue.RETRY_MINUTES), row.pk)
    row.refresh_from_db()
    assert row.state == "failed" and row.tries == len(queue.RETRY_MINUTES) + 1


def test_the_scheduler_records_each_run_and_leaves_heartbeats(monkeypatch):
    monkeypatch.setattr(run_scheduler, "JOBS", ["clear_problems", "no_such_job"])
    monkeypatch.setattr(run_scheduler, "close_old_connections", lambda: None)  # it would close the test's connection
    run_scheduler.Command().run_once()
    runs = {run.job: run for run in JobRun.objects.all()}
    assert runs["clear_problems"].ok and not runs["no_such_job"].ok
    assert "no_such_job" in runs["no_such_job"].output
    assert set(Heartbeat.objects.values_list("name", flat=True)) == {"scheduler", "worker"}


def test_the_lights_show_a_stopped_scheduler_and_failed_email():
    assert health.scheduler_check().level == health.BAD  # never ran
    Heartbeat.objects.create(name="scheduler", seen_at=timezone.now() - timedelta(hours=2))
    assert health.scheduler_check().level == health.WARN
    health.beat("scheduler")
    assert health.scheduler_check().level == health.OK
    assert health.email_check().level == health.OK
    SentEmail.objects.create(subject="Hi", recipients=["fan@example.com"], state="failed")
    assert health.email_check().level == health.BAD


def test_disk_space_is_a_problem_when_nearly_full():
    assert health.disk_check([{"label": "Server disk", "free": 50, "total": 100, "percent": 50}]).level == health.OK
    assert health.disk_check([{"label": "Server disk", "free": 10, "total": 100, "percent": 10}]).level == health.WARN
    assert health.disk_check([{"label": "Server disk", "free": 1, "total": 100, "percent": 1}]).level == health.BAD
    assert health.disks()  # the test's media folder, at least


def test_the_snapshot_measures_the_media_folder(media):
    (media / "styles").mkdir()
    (media / "styles" / "big.jpg").write_bytes(b"x" * 3000)
    (media / "2026-12").mkdir()
    (media / "2026-12" / "small.mp3").write_bytes(b"x" * 1000)
    (media / "note.txt").write_bytes(b"x" * 10)
    snapshot = health.take_snapshot()
    assert (snapshot.media_bytes, snapshot.media_files) == (4010, 3)
    assert snapshot.folders == [["styles", 3000], ["2026-12", 1000], ["(top level)", 10]]
    assert snapshot.largest[0] == ["styles/big.jpg", 3000] and snapshot.database_bytes > 0
    assert snapshot.b2_bytes is None  # no B2 in tests


def _grow(monkeypatch, gigabytes):
    """Yesterday's snapshot, and today's media folder ``gigabytes`` bigger."""
    StorageSnapshot.objects.create(day=timezone.localdate() - timedelta(days=1), media_bytes=10 * 1024 ** 3)
    monkeypatch.setattr(health, "measure_media", lambda root=None: {
        "media_bytes": int((10 + gigabytes) * 1024 ** 3), "media_files": 5, "folders": [], "largest": [["a.mp3", 9]]})


@override_settings(ENVIRONMENT="production")
def test_fast_media_growth_warns_the_admins_who_chose_it_once(monkeypatch):
    boss = member("boss", is_superuser=True, is_staff=True)
    Notifications.objects.create(user=boss, media_growth=True)
    quiet = member("quiet", is_superuser=True, is_staff=True)
    Notifications.objects.create(user=quiet)
    _grow(monkeypatch, 1.5)
    snapshot = health.take_snapshot()
    assert snapshot.warned
    (sent,) = mail.outbox
    assert sent.to == ["boss@example.com"] and "Media folder growing fast" in sent.subject
    assert "1.5 GB" in sent.body and "a.mp3" in sent.body
    health.take_snapshot()  # measured again the same day: no second email
    assert len(mail.outbox) == 1
    assert health.media_check(snapshot, SiteSettings.load()).level == health.WARN


@override_settings(ENVIRONMENT="production")
def test_growth_under_the_warning_says_nothing(monkeypatch):
    boss = member("boss", is_superuser=True, is_staff=True)
    Notifications.objects.create(user=boss, media_growth=True)
    change_settings(media_growth_warning_gb=2)
    _grow(monkeypatch, 1.5)
    assert not health.take_snapshot().warned and mail.outbox == []


@override_settings(ENVIRONMENT="staging")
def test_only_production_warns_about_growth(monkeypatch):
    boss = member("boss", is_superuser=True, is_staff=True)
    Notifications.objects.create(user=boss, media_growth=True)
    _grow(monkeypatch, 5)
    assert not health.take_snapshot().warned and mail.outbox == []


def test_old_records_are_cleared():
    long_ago = timezone.now() - timedelta(days=100)
    JobRun.objects.create(job="x", started_at=long_ago, finished_at=long_ago)
    JobRun.objects.create(job="x", started_at=timezone.now(), finished_at=timezone.now())
    SentEmail.objects.create(subject="old", queued_at=long_ago)
    SentEmail.objects.create(subject="new")
    assert health.clear_old() == {"job runs": 1, "worker tasks": 0, "emails": 1, "ignore marks": 0,
                                  "stuck job marks": 0}
    assert JobRun.objects.count() == 1 and SentEmail.objects.get().subject == "new"


def test_the_pages_are_for_admins_only(client, staff):
    SentEmail.objects.create(subject="Reset your password", recipients=["fan@example.com"], state="sent")
    StorageSnapshot.objects.create(day=timezone.localdate(), media_bytes=2048, largest=[["styles/big.jpg", 2048]],
                                   folders=[["styles", 2048]])
    page = client.get("/admin/core/sitehealth/").content.decode()
    assert "Database backup" in page and "Worker" in page and "Media growth" in page
    for address in ("/admin/core/sentemail/", "/admin/core/jobrun/", "/admin/core/backgroundjob/",
                    "/admin/core/storagesnapshot/",
                    f"/admin/core/storagesnapshot/{StorageSnapshot.objects.get().pk}/change/"):
        assert client.get(address).status_code == 200, address
    assert "fan@example.com" in client.get("/admin/core/sentemail/").content.decode()
    assert "styles/big.jpg" in client.get(
        f"/admin/core/storagesnapshot/{StorageSnapshot.objects.get().pk}/change/").content.decode()
    client.force_login(member("helper", is_staff=True))  # in the back office, but not an Admin
    assert client.get("/admin/core/sitehealth/").status_code == 403
    assert client.get("/admin/core/sentemail/").status_code == 403



def _job(status="RUNNING", hours=0, path="mnvibe.core.tasks.make_thumbnails", name="2026-12/flyer.jpg"):
    from mnvibe.core.models import BackgroundJob

    started = timezone.now() - timedelta(hours=hours)
    return BackgroundJob.objects.create(status=status, task_path=path, args_kwargs={"args": [name], "kwargs": {}},
                                        backend_name="default", run_after=started,
                                        started_at=started if status == "RUNNING" else None)


def test_ignored_jobs_keep_their_records_but_leave_the_counts(client, staff):
    stuck, failed = _job("RUNNING", hours=30), _job("FAILED")
    assert health.worker_check().level != health.OK
    client.post("/admin/core/backgroundjob/", {"action": "ignore_jobs", "_selected_action": [stuck.pk, failed.pk]})
    stuck.refresh_from_db(), failed.refresh_from_db()
    assert (stuck.status, failed.status) == ("RUNNING", "FAILED")  # left as they were
    summary = health.worker_check().summary
    assert "running over" not in summary and "failed" not in summary
    assert "By boss" in client.get(f"/admin/core/backgroundjob/{stuck.pk}/change/").content.decode()
    assert "Stop" not in client.get(f"/admin/core/backgroundjob/{stuck.pk}/change/").content.decode()
    client.post("/admin/core/backgroundjob/", {"action": "unignore_jobs", "_selected_action": [stuck.pk]})
    assert "running over" in health.worker_check().summary


def test_a_job_running_over_a_day_is_emailed_about_once_and_left_alone():
    boss = member("boss", is_superuser=True, is_staff=True)
    Notifications.objects.create(user=boss, stuck_jobs=True)
    stuck, busy = _job(hours=30), _job(hours=2, name="2026-12/new.jpg")
    started = f"{timezone.localtime(stuck.started_at):%Y/%m/%d %H:%M}"
    assert health.email_stuck() == [f"Resize a picture (2026-12/flyer.jpg), started {started}"]
    stuck.refresh_from_db(), busy.refresh_from_db()
    assert (stuck.status, busy.status) == ("RUNNING", "RUNNING") and not stuck.traceback
    (sent,) = mail.outbox
    assert sent.to == ["boss@example.com"] and "1 background job stuck" in sent.subject
    assert "2026-12/flyer.jpg" in sent.body
    assert health.email_stuck() == [] and len(mail.outbox) == 1  # once a job


def test_the_site_notifications_are_offered_to_admins_only(client):
    from mnvibe.accounts import roles

    client.force_login(member("boss", is_superuser=True, is_staff=True))
    page = client.get("/account/settings/notifications").content.decode()
    assert all(f"id_{name}" in page for name in ("backup_failures", "media_growth", "stuck_jobs"))
    for name, groups, extra in (("fan", [], {}), ("mod", [roles.MODERATOR], {"is_staff": True}),
                                ("helper", [], {"is_staff": True})):
        client.force_login(member(name, *groups, **extra))
        page = client.get("/account/settings/notifications").content.decode()
        assert "<legend>Site</legend>" not in page and "id_stuck_jobs" not in page, name
