"""Nightly backups: the database to a Backblaze B2 bucket and a NAS folder,
and the media files to the bucket.

The scheduler calls :func:`run_if_due` every hour; after 4 am it dumps the
database (``pg_dump``) once, saves it as ``mnvibe-<date>.sql.gz`` in each
place that's set up and deletes the copies no longer
needed there. Kept, in each place:

- daily: the last 7 days
- weekly: the first backup of each of the last 4 weeks (Sunday to Saturday)
- monthly: the first backup of each of the last 3 months (the 1st)
- yearly: the first backup of every year (January 1st), for ever

The bucket, key ID and application key are set in Site settings. The NAS
folder is ``ROLLING_BACKUP_DIR`` in .env (e.g. /mnt/nas/rollingBackups, a
folder that's already this environment's own; mounted into the web and
scheduler containers at /data/rolling-backups). The
application key is stored encrypted with a key made from SECRET_KEY, so a
copy of the database (staging's refresh from production, a backup) can't be
used to reach the bucket. In the bucket, each environment writes under its
own folder: ``<environment>/database/`` and ``<environment>/media/``. Media
is copied by :func:`back_up_media` (see below).

Admins who ticked "Backup failed" (Account → Notifications) are emailed at
the first failure of a day; the hourly retries that follow don't email again.
"""

import gzip
import logging
import os
import re
import shutil
import subprocess
import tempfile
from base64 import urlsafe_b64encode
from datetime import date, datetime, timedelta
from hashlib import sha256

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import connection
from django.utils import timezone
from django_tasks import task

log = logging.getLogger(__name__)

#: Local time after which the day's backup is made.
HOUR = 4
DAILY, WEEKLY, MONTHLY = 7, 4, 3

NAME = re.compile(r"^mnvibe-(\d{4}-\d{2}-\d{2})\.sql\.gz$")


class NotConfigured(Exception):
    pass


# --- The application key, encrypted in the database ---

def _fernet() -> Fernet:
    return Fernet(urlsafe_b64encode(sha256(b"mnvibe offsite backups:" + settings.SECRET_KEY.encode()).digest()))


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode() if text else ""


def decrypt(token: str) -> str:
    """The application key, or "" when it was saved with another SECRET_KEY."""
    try:
        return _fernet().decrypt(token.encode()).decode() if token else ""
    except InvalidToken:
        return ""


# --- Which backups to keep ---

def to_keep(days: list[date], today: date) -> set[date]:
    """The backup dates to keep, out of ``days``.

    >>> d = date.fromisoformat
    >>> sorted(to_keep([d("2026-12-01"), d("2026-12-02"), d("2026-12-09")], d("2026-12-09")))
    [datetime.date(2026, 12, 1), datetime.date(2026, 12, 9)]
    """
    keep = {day for day in days if (today - day).days < DAILY}

    def week(day: date):  # weeks start on Sunday
        return day - timedelta(days=(day.weekday() + 1) % 7)

    this_week, this_month = week(today), (today.year, today.month)
    # Weekly: the first backup of each week, for the last 4 weeks (this one included).
    for day in _firsts(days, week).values():
        if (this_week - week(day)).days < 7 * WEEKLY:
            keep.add(day)
    # Monthly: the first backup of each month, for the last 3 months (this one included).
    for (year, month), day in _firsts(days, lambda d: (d.year, d.month)).items():
        if (this_month[0] - year) * 12 + this_month[1] - month < MONTHLY:
            keep.add(day)
    # Yearly: the first backup of every year, for ever.
    keep.update(_firsts(days, lambda d: d.year).values())
    return keep


def _firsts(days, period) -> dict:
    firsts: dict = {}
    for day in sorted(days):
        firsts.setdefault(period(day), day)
    return firsts


# --- Making a backup ---

def _dump(path: str) -> None:
    """pg_dump the site's database into a gzipped file at ``path``."""
    db = connection.settings_dict
    env = {**os.environ, "PGPASSWORD": db.get("PASSWORD") or ""}
    command = ["pg_dump", "--clean", "--if-exists", "--no-owner",
               "-h", db.get("HOST") or "localhost", "-p", str(db.get("PORT") or 5432),
               "-U", db["USER"], "-d", db["NAME"]]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as dump, \
            gzip.open(path, "wb") as out:
        shutil.copyfileobj(dump.stdout, out)
        error = dump.stderr.read().decode(errors="replace").strip()
    if dump.returncode:
        raise RuntimeError(f"pg_dump failed: {error or dump.returncode}")


def b2_bucket(values):
    """The bucket set in Site settings, signed in."""
    from b2sdk.v2 import B2Api, InMemoryAccountInfo

    key = decrypt(values.backup_application_key)
    if not key:
        raise RuntimeError("the application key was saved with another SECRET_KEY: enter it again")
    api = B2Api(InMemoryAccountInfo())
    api.authorize_account("production", values.backup_key_id, key)
    return api.get_bucket_by_name(values.backup_bucket)


def _sse_b2():
    """Encrypted at rest by Backblaze."""
    from b2sdk.v2 import EncryptionAlgorithm, EncryptionMode, EncryptionSetting

    return EncryptionSetting(mode=EncryptionMode.SSE_B2, algorithm=EncryptionAlgorithm.AES256)


class B2:
    """This environment's database folder in the Backblaze B2 bucket."""

    label = "B2"

    def __init__(self, bucket):
        self.bucket = bucket
        self.folder = f"{settings.ENVIRONMENT}/database/"

    @staticmethod
    def set_up(values) -> bool:
        return bool(values.backup_bucket and values.backup_key_id and values.backup_application_key)

    @classmethod
    def connect(cls, values) -> "B2":
        return cls(b2_bucket(values))

    def save(self, path: str, name: str) -> None:
        self.bucket.upload_local_file(local_file=path, file_name=self.folder + name,
                                      content_type="application/gzip", encryption=_sse_b2())

    def copies(self):
        """(name, handle, when) for every file, old versions included (B2 keeps them)."""
        for version, _ in self.bucket.ls(self.folder, latest_only=False):
            yield version.file_name.removeprefix(self.folder), version, version.upload_timestamp

    def delete(self, version) -> None:
        self.bucket.delete_file_version(version.id_, version.file_name)


class Folder:
    """This environment's rolling backups folder on the NAS (ROLLING_BACKUP_DIR)."""

    label = "NAS"

    def __init__(self, path: str):
        self.path = path

    @staticmethod
    def set_up(values=None) -> bool:
        return bool(settings.ROLLING_BACKUP_DIR)

    @classmethod
    def connect(cls, values=None) -> "Folder":
        if not os.path.isdir(settings.ROLLING_BACKUP_DIR):
            raise RuntimeError(f"{settings.ROLLING_BACKUP_DIR} isn't there (is the NAS mounted?)")
        return cls(settings.ROLLING_BACKUP_DIR)

    def save(self, path: str, name: str) -> None:
        target = os.path.join(self.path, name)
        shutil.copyfile(path, target + ".partial")
        os.replace(target + ".partial", target)

    def copies(self):
        for entry in os.scandir(self.path):
            if entry.is_file():
                yield entry.name, entry.path, entry.stat().st_mtime

    def delete(self, path) -> None:
        os.remove(path)


PLACES = (B2, Folder)


def _keep_some(place, path: str, today: date) -> str:
    """Save today's dump in ``place`` and delete the copies no longer kept there."""
    name = f"mnvibe-{today.isoformat()}.sql.gz"
    place.save(path, name)
    found: dict[date, list] = {}
    for file_name, handle, when in place.copies():
        match = NAME.match(file_name)
        if match:
            found.setdefault(date.fromisoformat(match[1]), []).append((when, handle))
    kept = to_keep(list(found), today)
    deleted = 0
    for day, copies in found.items():
        # A kept day keeps its newest copy only: a backup made again replaces it.
        old = copies if day not in kept else sorted(copies, key=lambda c: c[0], reverse=True)[1:]
        for _, handle in old:
            place.delete(handle)
        deleted += day not in kept
    return f"{place.label}: saved {name}, {len(kept)} kept, {deleted} deleted"


def back_up(values, today: date, places=None) -> tuple[str, bool]:
    """Dump the database and save it in each place that's set up. Returns
    a summary and whether every place worked."""
    if places is None:
        places = [kind for kind in PLACES if kind.set_up(values)]
    if not places:
        raise NotConfigured("Backups aren't set up.")
    lines, ok = [], True
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "dump.sql.gz")
        _dump(path)
        lines.append(f"{os.path.getsize(path) / 1024 ** 2:.1f} MB")
        for place in places:
            try:
                lines.append(_keep_some(place.connect(values) if isinstance(place, type) else place,
                                        path, today))
            except Exception as error:  # the other places still get the backup
                log.exception("backup to %s failed", place.label)
                lines.append(f"{place.label} failed: {error}")
                ok = False
    return "; ".join(lines) + ".", ok


def run(now: datetime | None = None, places=None) -> str:
    """Back up now and record the result in Site settings. Raises if any
    place failed (after trying them all)."""
    from .models import SiteSettings

    local = timezone.localtime(now)
    today = local.date()
    values = SiteSettings.load()
    try:
        summary, ok = back_up(values, today, places)
    except NotConfigured:
        raise
    except Exception as error:  # noqa: BLE001 - recorded, emailed, then raised below
        summary, ok = str(error), False
    if ok:
        SiteSettings.objects.filter(pk=values.pk).update(backup_done_on=today, backup_status=summary[:500])
        return summary
    status = f"Failed {local:%Y-%m-%d %H:%M}: {summary}"[:500]
    SiteSettings.objects.filter(pk=values.pk).update(backup_status=status)
    if not values.backup_status.startswith(f"Failed {today.isoformat()}"):
        _tell_admins(status)
    raise RuntimeError(status)


def _tell_admins(status: str, what: str = "Database") -> None:
    """Email the Admins who chose "Backup failed"."""
    from django.contrib.auth import get_user_model
    from django.template.loader import render_to_string
    from django.urls import reverse

    from mnvibe.moderation.notify import send_email, site_url

    admins = get_user_model().objects.filter(is_superuser=True, is_active=True,
                                             notification_settings__backup_failures=True).exclude(email="")
    for admin in admins:
        body = render_to_string("core/email/backup_failed.txt", {
            "user": admin, "status": status, "what": what.lower(), "environment": settings.ENVIRONMENT,
            "site": site_url(),
            "settings_url": f"{settings.BACK_OFFICE_ORIGIN or site_url().rstrip('/')}"
                            f"{reverse('admin:core_sitesettings_changelist')}",
        })
        send_email.enqueue(admin.email, f"{what} backup failed", body)


def run_if_due(now: datetime | None = None) -> str | None:
    """The scheduler's hourly check: back up once a day, after 4 am, when set up."""
    from .models import SiteSettings

    local = timezone.localtime(now)
    values = SiteSettings.load()
    if local.hour < HOUR or values.backup_done_on == local.date():
        return None
    if not any(kind.set_up(values) for kind in PLACES):
        return None
    return run(now)


# --- Media: one copy of every file in B2, kept for ever ---
#
# <environment>/media/<path under MEDIA_ROOT>. New files are uploaded; a
# changed file (other size or modification time) replaces its copy; a file
# deleted from the site stays in B2. The first copy can take hours, so it
# runs on the worker (back_up_media), never in a web request or the
# scheduler's loop. Production only: staging's media is a copy of
# production's, and dev's media folder is usually a mount of staging's.

#: Folders under MEDIA_ROOT not copied: abandoned uploads, deleted after a day.
MEDIA_SKIP = ("pending",)
#: A Postgres advisory lock, so only one media copy runs at a time.
MEDIA_LOCK = 7_210_001


def _media_files(root: str):
    """(path under root with / separators, full path) for every file to copy."""
    for here, folders, files in os.walk(root):
        if os.path.samefile(here, root):
            folders[:] = [f for f in folders if f not in MEDIA_SKIP]
        for name in files:
            path = os.path.join(here, name)
            yield os.path.relpath(path, root).replace(os.sep, "/"), path


def sync_media(bucket, root: str | None = None) -> str:
    """Copy new and changed media files to the bucket. Returns a summary;
    raises if any file couldn't be copied (after trying them all)."""
    root = root or settings.MEDIA_ROOT
    folder = f"{settings.ENVIRONMENT}/media/"
    there: dict[str, list] = {}
    for version, _ in bucket.ls(folder, latest_only=False, recursive=True):
        there.setdefault(version.file_name, []).append(version)
    new = changed = same = 0
    errors = []
    for relative, path in _media_files(root):
        name = folder + relative
        stat = os.stat(path)
        modified = str(int(stat.st_mtime * 1000))
        versions = sorted(there.get(name, ()), key=lambda v: v.upload_timestamp, reverse=True)
        latest = versions[0] if versions else None
        if latest and latest.size == stat.st_size and \
                (latest.file_info or {}).get("src_last_modified_millis") == modified:
            same += 1
            old = versions[1:]
        else:
            try:
                bucket.upload_local_file(local_file=path, file_name=name, encryption=_sse_b2(),
                                         file_info={"src_last_modified_millis": modified})
            except Exception as error:  # the other files still get copied
                log.exception("media backup of %s failed", relative)
                errors.append(f"{relative}: {error}")
                continue
            new, changed = (new, changed + 1) if latest else (new + 1, changed)
            old = versions
        for version in old:  # one copy of each file
            bucket.delete_file_version(version.id_, version.file_name)
    summary = f"{new} new, {changed} changed, {same} already there"
    if errors:
        raise RuntimeError(f"{summary}; {len(errors)} failed, e.g. {errors[0]}")
    return summary + "."


def media_wanted(values) -> bool:
    return B2.set_up(values) and settings.ENVIRONMENT == "production"


def run_media(now: datetime | None = None, bucket=None) -> str | None:
    """Copy the media now and record the result in Site settings."""
    from .models import SiteSettings

    local = timezone.localtime(now)
    today = local.date()
    values = SiteSettings.load()
    try:
        summary = sync_media(bucket or b2_bucket(values))
    except Exception as error:  # noqa: BLE001 - recorded and emailed
        status = f"Failed {local:%Y-%m-%d %H:%M}: {error}"[:500]
        SiteSettings.objects.filter(pk=values.pk).update(media_backup_status=status)
        if not values.media_backup_status.startswith(f"Failed {today.isoformat()}"):
            _tell_admins(status, what="Media")
        return None
    SiteSettings.objects.filter(pk=values.pk).update(media_backup_done_on=today, media_backup_status=summary)
    return summary


@task()
def back_up_media(force: bool = False) -> None:
    """The worker's media copy: once a day unless ``force``; skipped while
    another copy is running."""
    from .models import SiteSettings

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [MEDIA_LOCK])
        if not cursor.fetchone()[0]:
            return
    try:
        values = SiteSettings.load()
        if media_wanted(values) and (force or values.media_backup_done_on != timezone.localdate()):
            run_media()
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [MEDIA_LOCK])


def media_if_due(now: datetime | None = None) -> bool:
    """The scheduler's hourly check: start the day's media copy after 4 am."""
    from .models import SiteSettings

    local = timezone.localtime(now)
    values = SiteSettings.load()
    if local.hour < HOUR or values.media_backup_done_on == local.date() or not media_wanted(values):
        return False
    back_up_media.enqueue()
    return True
