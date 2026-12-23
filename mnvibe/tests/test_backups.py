"""Nightly database backups to Backblaze B2 and the NAS: what's kept, the run, the keys in Site settings."""

from datetime import date, datetime, timedelta
from io import StringIO
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.forms.models import model_to_dict
from django.utils import timezone

from mnvibe.core import backups
from mnvibe.core.admin import SiteSettingsForm
from mnvibe.core.models import SiteSettings, site_settings

pytestmark = pytest.mark.django_db
CHICAGO = ZoneInfo("America/Chicago")
d = date.fromisoformat


def every_day(start: date, end: date) -> set[date]:
    """Back up daily from start to end, pruning after each, like the bucket."""
    days: set[date] = set()
    day = start
    while day <= end:
        days = backups.to_keep([*days, day], day)
        day += timedelta(days=1)
    return days


def test_what_a_year_of_daily_backups_leaves():
    kept = every_day(d("2026-01-01"), d("2027-03-17"))  # a Wednesday
    daily = {d("2027-03-17") - timedelta(days=n) for n in range(7)}
    weekly = {d("2027-02-21"), d("2027-02-28"), d("2027-03-07"), d("2027-03-14")}  # Sundays
    monthly = {d("2027-01-01"), d("2027-02-01"), d("2027-03-01")}
    yearly = {d("2026-01-01"), d("2027-01-01")}
    assert kept == daily | weekly | monthly | yearly


def test_yearly_backups_are_kept_for_ever():
    kept = every_day(d("2020-01-01"), d("2026-06-30"))
    assert {d(f"{year}-01-01") for year in range(2020, 2027)} <= kept


def test_a_missed_day_falls_to_the_next_backup():
    days = [d("2026-12-30"), d("2027-01-02"), d("2027-01-03")]  # no backup on Jan 1st
    assert d("2027-01-02") in backups.to_keep(days, d("2027-04-20"))


def test_the_application_key_is_encrypted(settings):
    token = backups.encrypt("K005secret")
    assert token != "K005secret" and backups.decrypt(token) == "K005secret"
    settings.SECRET_KEY = "another server's key"
    assert backups.decrypt(token) == ""


class FakeBucket:
    def __init__(self, names=()):
        self.files = [self._version(name, n) for n, name in enumerate(names)]
        self.uploaded = []

    @staticmethod
    def _version(name, timestamp, size=0, file_info=None):
        return SimpleNamespace(file_name=name, id_=f"id-{name}-{timestamp}", upload_timestamp=timestamp,
                               size=size, file_info=file_info or {})

    def upload_local_file(self, local_file, file_name, **options):
        with open(local_file, "rb") as file:
            content = file.read()
        self.uploaded.append((file_name, content, options))
        self.files.append(self._version(file_name, 10_000 + len(self.uploaded), len(content),
                                        options.get("file_info")))

    def ls(self, folder, latest_only=True, recursive=False):
        return [(v, None) for v in self.files if v.file_name.startswith(folder)]

    def delete_file_version(self, file_id, file_name):
        self.files = [v for v in self.files if v.id_ != file_id]


@pytest.fixture
def fake_dump(monkeypatch):
    def dump(path):
        with open(path, "wb") as out:
            out.write(b"dump")
    monkeypatch.setattr(backups, "_dump", dump)


@pytest.fixture
def set_up(settings):
    settings.ENVIRONMENT = "production"
    SiteSettings.load()
    SiteSettings.objects.update(backup_bucket="mnvibe-backups", backup_key_id="005abc",
                                backup_application_key=backups.encrypt("K005secret"))


def test_upload_and_prune(settings, fake_dump, set_up):
    settings.ENVIRONMENT = "production"
    bucket = FakeBucket([
        "production/database/mnvibe-2026-12-01.sql.gz",   # the 1st: kept (monthly)
        "production/database/mnvibe-2026-12-02.sql.gz",   # a week old: deleted
        "production/database/mnvibe-2026-12-09.sql.gz",   # made earlier today: replaced
        "production/database/notes.txt",                  # not a backup: left alone
        "staging/database/mnvibe-2026-12-02.sql.gz",      # another environment: left alone
    ])
    summary = backups.run(datetime(2026, 12, 9, 4, 30, tzinfo=CHICAGO), [backups.B2(bucket)])
    name, content, options = bucket.uploaded[0]
    assert name == "production/database/mnvibe-2026-12-09.sql.gz" and content == b"dump"
    assert options["encryption"].mode.name == "SSE_B2"
    assert sorted(v.file_name for v in bucket.files) == [
        "production/database/mnvibe-2026-12-01.sql.gz", "production/database/mnvibe-2026-12-09.sql.gz",
        "production/database/notes.txt", "staging/database/mnvibe-2026-12-02.sql.gz"]
    assert len([v for v in bucket.files if v.file_name.endswith("12-09.sql.gz")]) == 1
    assert summary == "0.0 MB; B2: saved mnvibe-2026-12-09.sql.gz, 2 kept, 1 deleted."
    values = site_settings()
    assert values.backup_done_on == d("2026-12-09") and values.backup_status == summary


def test_the_nas_folder(settings, fake_dump, tmp_path):
    settings.ROLLING_BACKUP_DIR = str(tmp_path)
    for name in ("mnvibe-2026-12-01.sql.gz", "mnvibe-2026-12-02.sql.gz", "notes.txt"):
        (tmp_path / name).write_bytes(b"old")
    assert backups.run_if_due(datetime(2026, 12, 9, 4, 30, tzinfo=CHICAGO)).endswith(
        "NAS: saved mnvibe-2026-12-09.sql.gz, 2 kept, 1 deleted.")  # set up by .env alone
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "mnvibe-2026-12-01.sql.gz", "mnvibe-2026-12-09.sql.gz", "notes.txt"]
    assert (tmp_path / "mnvibe-2026-12-09.sql.gz").read_bytes() == b"dump"


def test_one_place_failing_doesnt_stop_the_other(settings, fake_dump, set_up, tmp_path):
    settings.ENVIRONMENT, settings.ROLLING_BACKUP_DIR = "production", str(tmp_path / "not-mounted")
    bucket = FakeBucket()
    with pytest.raises(RuntimeError):
        backups.run(datetime(2026, 12, 9, 4, 30, tzinfo=CHICAGO), [backups.B2(bucket), backups.Folder])
    assert bucket.uploaded
    values = site_settings()
    assert values.backup_done_on is None  # tried again next hour
    assert values.backup_status.startswith("Failed 2026-12-09 04:30: 0.0 MB; B2: saved mnvibe-2026-12-09.sql.gz")
    assert "NAS failed: " in values.backup_status and "isn't there (is the NAS mounted?)" in values.backup_status


def test_a_failure_is_recorded(monkeypatch, set_up):
    def broken(path):
        raise RuntimeError("pg_dump failed: no database")
    monkeypatch.setattr(backups, "_dump", broken)
    with pytest.raises(RuntimeError):
        backups.run(datetime(2026, 12, 9, 4, 30, tzinfo=CHICAGO), [backups.B2(FakeBucket())])
    values = site_settings()
    assert values.backup_done_on is None
    assert values.backup_status == "Failed 2026-12-09 04:30: pg_dump failed: no database"


def test_once_a_day_after_4_am(monkeypatch, set_up):
    runs = []
    monkeypatch.setattr(backups, "run", lambda now=None: runs.append(now) or "done")
    assert backups.run_if_due(datetime(2026, 12, 9, 3, 59, tzinfo=CHICAGO)) is None
    assert backups.run_if_due(datetime(2026, 12, 9, 4, 0, tzinfo=CHICAGO)) == "done"
    SiteSettings.objects.update(backup_done_on=d("2026-12-09"))
    assert backups.run_if_due(datetime(2026, 12, 9, 5, 0, tzinfo=CHICAGO)) is None
    assert len(runs) == 1


def test_nothing_happens_until_it_is_set_up(monkeypatch):
    monkeypatch.setattr(backups, "run", lambda now=None: pytest.fail("ran"))
    assert backups.run_if_due(datetime(2026, 12, 9, 12, 0, tzinfo=CHICAGO)) is None
    call_command("back_up")


def test_the_command_says_when_it_is_not_set_up():
    from django.core.management import CommandError

    with pytest.raises(CommandError, match="Backups aren't set up"):
        call_command("back_up", "--now")


def form_data(**changes):
    data = {k: v for k, v in model_to_dict(site_settings()).items() if v is not None}
    return {**data, **changes}


def test_the_key_is_saved_encrypted_and_never_shown(client, staff):
    url = f"/admin/core/sitesettings/{site_settings().pk}/change/"
    page = client.get(url).content.decode()
    assert ">Backups</h2>" in page and 'name="application_key"' in page and "NAS folder" in page
    client.post(url, form_data(backup_bucket="mnvibe-backups", backup_key_id="005abc",
                               application_key="K005secret"))
    stored = site_settings().backup_application_key
    assert stored and "K005secret" not in stored and backups.decrypt(stored) == "K005secret"
    page = client.get(url).content.decode()
    assert "K005secret" not in page and "Saved" in page


def test_a_blank_key_keeps_the_saved_one_and_it_can_be_removed():
    SiteSettings.load()
    SiteSettings.objects.update(backup_application_key=backups.encrypt("K005secret"))
    form = SiteSettingsForm(form_data(application_key=""), instance=site_settings())
    assert form.is_valid(), form.errors
    form.save()
    assert backups.decrypt(site_settings().backup_application_key) == "K005secret"
    form = SiteSettingsForm(form_data(clear_application_key="on"), instance=site_settings())
    assert form.is_valid()
    form.save()
    assert site_settings().backup_application_key == ""


def test_back_up_now_button(client, staff, monkeypatch):
    monkeypatch.setattr(backups, "run", lambda: "Uploaded production/database/mnvibe-2026-12-09.sql.gz")
    url = f"/admin/core/sitesettings/{site_settings().pk}/change/"
    assert 'name="_backup_now"' in client.get(url).content.decode()
    response = client.post(url, form_data(_backup_now="1"), follow=True)
    assert "Uploaded production/database/mnvibe-2026-12-09.sql.gz" in response.content.decode()

    def broken():
        raise backups.NotConfigured("Backups aren't set up.")
    monkeypatch.setattr(backups, "run", broken)
    response = client.post(url, form_data(_backup_now="1"), follow=True)
    assert "Backup failed: Backups aren&#x27;t set up." in response.content.decode()


def test_anonymizing_clears_the_keys(settings, set_up):
    settings.ENVIRONMENT = "staging"
    call_command("anonymize_users", "--yes", stdout=StringIO())
    values = site_settings()
    assert (values.backup_bucket, values.backup_key_id, values.backup_application_key) == ("", "", "")


# --- The opt-in email when a backup fails ---

def test_admins_who_chose_it_are_emailed_once_a_day(monkeypatch, set_up, mailoutbox):
    from mnvibe.accounts.models import Notifications, User

    boss = User.objects.create_user("boss", "boss@example.com", "pw", is_staff=True, is_superuser=True)
    Notifications.objects.create(user=boss, backup_failures=True)
    User.objects.create_user("quiet", "quiet@example.com", "pw", is_superuser=True)  # didn't choose it
    mod = User.objects.create_user("mod", "mod@example.com", "pw")
    Notifications.objects.create(user=mod, backup_failures=True)  # not an Admin

    def broken(path):
        raise RuntimeError("pg_dump failed: no database")
    monkeypatch.setattr(backups, "_dump", broken)
    for hour in (4, 5):  # the hourly retry doesn't email again
        with pytest.raises(RuntimeError):
            backups.run(datetime(2026, 12, 9, hour, 10, tzinfo=CHICAGO), [backups.B2(FakeBucket())])
    assert [m.to for m in mailoutbox] == [["boss@example.com"]]
    assert "Database backup failed" in mailoutbox[0].subject
    assert "Failed 2026-12-09 04:10: pg_dump failed: no database" in mailoutbox[0].body
    assert "/admin/core/sitesettings/" in mailoutbox[0].body

    with pytest.raises(RuntimeError):  # the next day emails again
        backups.run(datetime(2026, 12, 10, 4, 10, tzinfo=CHICAGO), [backups.B2(FakeBucket())])
    assert len(mailoutbox) == 2


def test_only_admins_are_offered_the_choice(client, staff):
    from mnvibe.accounts import roles
    from mnvibe.accounts.models import User

    page = client.get("/account/settings/notifications").content.decode()
    assert "<legend>Site</legend>" in page and '<label for="id_backup_failures">Backup failed</label>' in page
    client.post("/account/settings/notifications", {"backup_failures": "on", "queue": "none", "cases": "none", "my_feed": "off"})
    assert User.objects.get(pk=staff.pk).notifications.backup_failures

    mod = User.objects.create_user("mod", "mod@example.com", "pw")
    roles.give(mod, roles.USER, roles.CONTRIBUTOR, roles.MODERATOR)
    client.force_login(mod)
    assert "Backup failed" not in client.get("/account/settings/notifications").content.decode()


# --- Media: one copy of every file in B2, kept for ever ---

def test_media_copy(settings, tmp_path, set_up):
    settings.ENVIRONMENT, settings.MEDIA_ROOT = "production", str(tmp_path)
    (tmp_path / "pictures").mkdir()
    (tmp_path / "pictures" / "a.jpg").write_bytes(b"aaa")
    (tmp_path / "pending").mkdir()
    (tmp_path / "pending" / "half-uploaded.mp3").write_bytes(b"...")
    (tmp_path / "logo.png").write_bytes(b"logo")
    bucket = FakeBucket()

    assert backups.sync_media(bucket) == "2 new, 0 changed, 0 already there."
    assert sorted(v.file_name for v in bucket.files) == ["production/media/logo.png",
                                                         "production/media/pictures/a.jpg"]
    assert bucket.uploaded[0][2]["encryption"].mode.name == "SSE_B2"

    assert backups.sync_media(bucket) == "0 new, 0 changed, 2 already there."  # nothing uploaded again
    assert len(bucket.uploaded) == 2

    (tmp_path / "pictures" / "a.jpg").write_bytes(b"changed")
    (tmp_path / "logo.png").unlink()  # deleted from the site: kept in B2
    (tmp_path / "pictures" / "b.jpg").write_bytes(b"bbb")
    assert backups.sync_media(bucket) == "1 new, 1 changed, 0 already there."
    names = sorted(v.file_name for v in bucket.files)
    assert names == ["production/media/logo.png", "production/media/pictures/a.jpg",
                     "production/media/pictures/b.jpg"]  # one copy of a.jpg, the new one
    assert [v.size for v in bucket.files if v.file_name.endswith("a.jpg")] == [7]


def test_media_result_and_failure(settings, tmp_path, set_up, monkeypatch, mailoutbox):
    from mnvibe.accounts.models import Notifications, User

    boss = User.objects.create_user("boss", "boss@example.com", "pw", is_superuser=True)
    Notifications.objects.create(user=boss, backup_failures=True)
    settings.MEDIA_ROOT = str(tmp_path)
    (tmp_path / "a.jpg").write_bytes(b"aaa")
    when = datetime(2026, 12, 9, 4, 30, tzinfo=CHICAGO)
    assert backups.run_media(when, FakeBucket()) == "1 new, 0 changed, 0 already there."
    values = site_settings()
    assert values.media_backup_done_on == d("2026-12-09") and values.media_backup_status.startswith("1 new")

    class Broken(FakeBucket):
        def upload_local_file(self, *args, **kwargs):
            raise OSError("connection reset")
    for _ in range(2):  # emailed once a day
        assert backups.run_media(datetime(2026, 12, 10, 5, 0, tzinfo=CHICAGO), Broken()) is None
    assert site_settings().media_backup_status == (
        "Failed 2026-12-10 05:00: 0 new, 0 changed, 0 already there; 1 failed, e.g. a.jpg: connection reset")
    assert [m.subject.split("] ")[1] for m in mailoutbox] == ["Media backup failed"]


def test_media_copy_starts_once_a_day_after_4_am(monkeypatch, set_up):
    queued = []
    monkeypatch.setattr(backups, "back_up_media", SimpleNamespace(enqueue=lambda **kw: queued.append(kw)))
    assert not backups.media_if_due(datetime(2026, 12, 9, 3, 0, tzinfo=CHICAGO))
    assert backups.media_if_due(datetime(2026, 12, 9, 4, 0, tzinfo=CHICAGO))
    SiteSettings.objects.update(media_backup_done_on=d("2026-12-09"))
    assert not backups.media_if_due(datetime(2026, 12, 9, 5, 0, tzinfo=CHICAGO))
    assert len(queued) == 1


def test_no_media_copy_without_b2(monkeypatch):
    monkeypatch.setattr(backups, "back_up_media", SimpleNamespace(enqueue=lambda **kw: pytest.fail("queued")))
    assert not backups.media_if_due(datetime(2026, 12, 9, 12, 0, tzinfo=CHICAGO))


def test_back_up_now_queues_the_media_copy(client, staff, monkeypatch, set_up):
    queued = []
    monkeypatch.setattr(backups, "run", lambda: "1.3 MB.")
    monkeypatch.setattr(backups, "back_up_media", SimpleNamespace(enqueue=lambda **kw: queued.append(kw)))
    url = f"/admin/core/sitesettings/{site_settings().pk}/change/"
    page = client.post(url, form_data(_backup_now="1"), follow=True).content.decode()
    assert "Media: copying to B2 in the background." in page and queued == [{"force": True}]


def test_the_worker_job_copies_once_a_day_unless_forced(monkeypatch, set_up):
    runs = []
    monkeypatch.setattr(backups, "run_media", lambda: runs.append(1))
    backups.back_up_media.call()
    SiteSettings.objects.update(media_backup_done_on=timezone.localdate())
    backups.back_up_media.call()  # done today
    backups.back_up_media.call(force=True)
    assert len(runs) == 2


@pytest.mark.parametrize("environment", ["staging", "dev"])
def test_only_production_copies_media(settings, monkeypatch, set_up, environment):
    settings.ENVIRONMENT = environment  # staging's media is a copy of production's; dev's is staging's
    monkeypatch.setattr(backups, "back_up_media", SimpleNamespace(enqueue=lambda **kw: pytest.fail("queued")))
    assert not backups.media_if_due(datetime(2026, 12, 9, 12, 0, tzinfo=CHICAGO))
    from django.core.management import CommandError

    with pytest.raises(CommandError, match="No media backup here"):
        call_command("back_up", "--media")
