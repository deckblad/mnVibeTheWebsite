"""The back office's Site health page and the daily storage snapshot.

Site health (:func:`checks`) is one light per thing that can quietly stop: the backups, the scheduler, the worker,
email, disk space and media growth. Each light is worked out when the page opens, from what's already recorded:

* the backups' results in Site settings;
* heartbeats (:func:`beat`): the scheduler writes its own every hour and queues :func:`mnvibe.core.tasks.heartbeat`
  for the worker, so a stopped worker shows even when nothing else is queued;
* the scheduler's job runs (JobRun), the worker's task results (django_tasks_db) and the email log (SentEmail);
* the free space on the disks the site writes to, measured there and then;
* the latest StorageSnapshot (:func:`take_snapshot`), made once a day by the worker: the media folder's size, by
  top folder, with its biggest files, the database's size and the B2 bucket's.

When production's media folder grows more than Site settings' "Media growth warning" in a day, Admins who chose
"Media growth" (Account → Notifications) are emailed, once for that snapshot.
"""

import heapq
import logging
import os
import shutil
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone

from . import backups
from .models import (
    Heartbeat,
    IgnoredJob,
    JobRun,
    Problem,
    SentEmail,
    SiteSettings,
    StorageSnapshot,
    StuckJobEmail,
)

log = logging.getLogger(__name__)

OK, WARN, BAD, OFF = "ok", "warn", "bad", "off"
LABELS = {OK: "OK", WARN: "Warning", BAD: "Problem", OFF: "Off"}

#: How many of the media folder's biggest files a snapshot keeps.
LARGEST = 25
#: Free space below these percentages is a warning, then a problem.
DISK_WARN, DISK_BAD = 15, 5
#: A worker task still running after this long is probably stuck (the first media copy can take hours).
STUCK_HOURS = 6
#: Days the scheduler's job runs and the worker's finished tasks are kept; emails are kept longer.
KEEP_RUNS_DAYS, KEEP_EMAILS_DAYS = 30, 90


@dataclass
class Check:
    name: str
    level: str
    summary: str
    link: str = ""

    @property
    def label(self) -> str:
        return LABELS[self.level]


def size(num: float | None) -> str:
    """Bytes for people: 1.2 GB, 340 MB, 12 KB.

    >>> size(1536), size(5 * 1024 ** 3), size(3 * 1024 ** 4), size(None)
    ('1.5 KB', '5.0 GB', '3.0 TB', '-')
    """
    if num is None:
        return "-"
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024 or unit == "TB":
            return f"{num:.0f} {unit}" if unit == "bytes" else f"{num:.1f} {unit}"
        num /= 1024
    return ""


def ago(when) -> str:
    """How long ago, roughly: just now, 5 minutes ago, 3 hours ago, 2 days ago."""
    minutes = int((timezone.now() - when).total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} minute{'s' * (minutes != 1)} ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} hour{'s' * (minutes // 60 != 1)} ago"
    return f"{minutes // 1440} days ago"


# --- Heartbeats ---

def beat(name: str) -> None:
    Heartbeat.objects.update_or_create(name=name, defaults={"seen_at": timezone.now()})


def _seen(name: str):
    row = Heartbeat.objects.filter(name=name).first()
    return row.seen_at if row else None


# --- The checks ---

def _backup_check(name, set_up, done_on, status, link) -> Check:
    if not set_up:
        return Check(name, OFF, "Not set up here.", link)
    local = timezone.localtime()
    due = local.date() if local.hour > backups.HOUR else local.date() - timedelta(days=1)
    if done_on and done_on >= due and not status.startswith("Failed"):
        return Check(name, OK, f"{done_on:%Y/%m/%d}: {status}", link)
    if status.startswith("Failed"):
        return Check(name, BAD, status, link)
    return Check(name, WARN, f"Last one: {done_on:%Y/%m/%d}." if done_on else "None yet.", link)


def backup_checks(values: SiteSettings) -> list[Check]:
    link = "/admin/core/sitesettings/"
    database = _backup_check("Database backup", any(kind.set_up(values) for kind in backups.PLACES),
                             values.backup_done_on, values.backup_status, link)
    if settings.ENVIRONMENT != "production":
        media = Check("Media backup", OFF, "Production only.", link)
    else:
        media = _backup_check("Media backup", backups.media_wanted(values), values.media_backup_done_on,
                              values.media_backup_status, link)
    return [database, media]


def scheduler_check() -> Check:
    link = "/admin/core/jobrun/"
    seen = _seen("scheduler")
    if seen is None:
        return Check("Scheduler", BAD, "It hasn't run yet.", link)
    age = timezone.now() - seen
    failed = JobRun.objects.filter(ok=False, started_at__gte=timezone.now() - timedelta(days=1)).count()
    summary = f"Last ran: {ago(seen)}."
    if failed:
        summary += f" {failed} failed job run{'s' * (failed != 1)} in the last 24 hours."
    if age > timedelta(hours=3):
        return Check("Scheduler", BAD, summary + " It may have stopped.", link)
    if age > timedelta(minutes=75) or failed:
        return Check("Scheduler", WARN, summary, link)
    return Check("Scheduler", OK, summary, link)


def worker_check() -> Check:
    from django_tasks_db.models import DBTaskResult

    link = "/admin/core/backgroundjob/"
    now = timezone.now()
    day = now - timedelta(days=1)
    results = DBTaskResult.objects.all()
    counts = results.exclude(id__in=IgnoredJob.objects.values("job_id")).aggregate(
        waiting=Count("id", filter=Q(status="READY", run_after__lte=now - timedelta(minutes=15))),
        failed=Count("id", filter=Q(status="FAILED", finished_at__gte=day)),
        stuck=Count("id", filter=Q(status="RUNNING", started_at__lt=now - timedelta(hours=STUCK_HOURS))),
        running=Count("id", filter=Q(status="RUNNING", started_at__gte=now - timedelta(hours=STUCK_HOURS))),
    )
    seen = _seen("worker")
    finished = results.filter(finished_at__isnull=False).order_by("-finished_at").values_list(
        "finished_at", flat=True).first()
    last = max([t for t in (seen, finished) if t], default=None)
    notes = []
    if counts["waiting"]:
        notes.append(f"{counts['waiting']} waiting over 15 minutes")
    if counts["failed"]:
        notes.append(f"{counts['failed']} failed in the last 24 hours")
    if counts["stuck"]:
        notes.append(f"{counts['stuck']} running over {STUCK_HOURS} hours")
    summary = (f"Last job: {ago(last)}." if last else "No jobs yet.") + (f" {'; '.join(notes).capitalize()}."
                                                                         if notes else "")
    alive = last and now - last < timedelta(hours=2)
    if not alive and not counts["running"]:
        return Check("Worker", BAD, summary + " It may have stopped.", link)
    if not alive:
        return Check("Worker", WARN, summary + " It's busy with a long job.", link)
    return Check("Worker", WARN if notes else OK, summary, link)


def email_check() -> Check:
    link = "/admin/core/sentemail/"
    day = timezone.now() - timedelta(days=1)
    counts = SentEmail.objects.filter(queued_at__gte=day).aggregate(
        sent=Count("id", filter=Q(state=SentEmail.State.SENT)),
        failed=Count("id", filter=Q(state=SentEmail.State.FAILED)),
        retrying=Count("id", filter=Q(state=SentEmail.State.RETRYING)))
    summary = f"{counts['sent']} sent in the last 24 hours."
    if counts["failed"]:
        return Check("Email", BAD, summary + f" {counts['failed']} failed.", link)
    if counts["retrying"]:
        return Check("Email", WARN, summary + f" {counts['retrying']} waiting to try again.", link)
    return Check("Email", OK, summary, link)


def disks() -> list[dict]:
    """The disks the site writes to: label, total, free and percent free; one row per disk."""
    places = [("Server disk", "/"), ("Media folder", settings.MEDIA_ROOT)]
    if settings.ROLLING_BACKUP_DIR:
        places.append(("NAS backups folder", settings.ROLLING_BACKUP_DIR))
    found: dict[int, dict] = {}
    for label, path in places:
        try:
            device = os.stat(path).st_dev
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        if device in found:
            found[device]["label"] += f", {label.lower()}"
            continue
        found[device] = {"label": label, "total": usage.total, "free": usage.free,
                         "percent": round(usage.free * 100 / usage.total) if usage.total else 0}
    return list(found.values())


def disk_check(rows: list[dict]) -> Check:
    if not rows:
        return Check("Disk space", OFF, "Couldn't be measured.")
    worst = min(rows, key=lambda row: row["percent"])
    summary = "; ".join(f"{row['label']}: {size(row['free'])} free ({row['percent']}%)" for row in rows) + "."
    level = BAD if worst["percent"] < DISK_BAD else WARN if worst["percent"] < DISK_WARN else OK
    return Check("Disk space", level, summary)


def growth(snapshot: StorageSnapshot | None):
    """(bytes the media folder grew since the snapshot before, days between them), or None."""
    if snapshot is None:
        return None
    before = StorageSnapshot.objects.filter(day__lt=snapshot.day).order_by("-day").first()
    if before is None:
        return None
    return snapshot.media_bytes - before.media_bytes, (snapshot.day - before.day).days


def over_warning(grew, values: SiteSettings) -> bool:
    if grew is None:
        return False
    change, days = grew
    return change > float(values.media_growth_warning_gb) * 1024 ** 3 * days


def media_check(snapshot: StorageSnapshot | None, values: SiteSettings) -> Check:
    link = "/admin/core/storagesnapshot/"
    if snapshot is None:
        return Check("Media growth", OFF, "Not measured yet.", link)
    grew = growth(snapshot)
    summary = f"{size(snapshot.media_bytes)} on {snapshot.day:%Y/%m/%d}"
    if grew:
        change, days = grew
        summary += f", {'+' if change >= 0 else ''}{size(change)} in {days} day{'s' * (days != 1)}"
    summary += "."
    if snapshot.day < timezone.localdate() - timedelta(days=1):
        return Check("Media growth", WARN, summary + " Not measured since.", link)
    if settings.ENVIRONMENT == "production" and over_warning(grew, values):
        return Check("Media growth", WARN, summary + f" Over the warning of {values.media_growth_warning_gb} GB a"
                                                     " day.", link)
    return Check("Media growth", OK, summary, link)


def problems_check() -> Check:
    open_ = Problem.objects.filter(resolved=False)
    recent = open_.filter(last_seen__gte=timezone.now() - timedelta(days=1)).count()
    return Check("Problems", OK, f"{open_.count()} open, {recent} seen in the last 24 hours.",
                 "/admin/core/problem/?resolved__exact=0")


def checks() -> list[Check]:
    values = SiteSettings.load()
    snapshot = StorageSnapshot.objects.order_by("-day").first()
    found = [*backup_checks(values), scheduler_check(), worker_check(), email_check(), disk_check(disks()),
             media_check(snapshot, values), problems_check()]
    return found


# --- Storage ---

def database_bytes() -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_database_size(current_database())")
        return cursor.fetchone()[0]


def measure_media(root: str | None = None) -> dict:
    """The media folder's total size and file count, size by top folder, and its biggest files."""
    root = root or settings.MEDIA_ROOT
    total = files = 0
    folders: dict[str, int] = {}
    biggest: list[tuple[int, str]] = []
    for here, _, names in os.walk(root):
        relative = os.path.relpath(here, root).replace(os.sep, "/")
        top = "(top level)" if relative == "." else relative.split("/")[0]
        for name in names:
            try:
                length = os.lstat(os.path.join(here, name)).st_size
            except OSError:
                continue
            total += length
            files += 1
            folders[top] = folders.get(top, 0) + length
            path = name if relative == "." else f"{relative}/{name}"
            item = (length, path)
            if len(biggest) < LARGEST:
                heapq.heappush(biggest, item)
            else:
                heapq.heappushpop(biggest, item)
    return {"media_bytes": total, "media_files": files,
            "folders": [[name, length] for name, length in sorted(folders.items(), key=lambda kv: kv[1],
                                                                  reverse=True)],
            "largest": [[path, length] for length, path in sorted(biggest, reverse=True)]}


def b2_bytes(values: SiteSettings) -> int | None:
    """Everything stored in the bucket, every environment and old version included (what's paid for)."""
    if not backups.B2.set_up(values):
        return None
    try:
        bucket = backups.b2_bucket(values)
        return sum(version.size for version, _ in bucket.ls("", latest_only=False, recursive=True))
    except Exception:
        log.exception("couldn't measure the B2 bucket")
        return None


def b2_dollars(num: int | None, values: SiteSettings) -> float | None:
    """A month's B2 storage at Site settings' price per TB."""
    if num is None:
        return None
    return num / 1000 ** 4 * float(values.b2_price_per_tb)


def take_snapshot(today=None) -> StorageSnapshot:
    """Measure today's storage (again, if it was already measured) and warn about fast media growth."""
    values = SiteSettings.load()
    today = today or timezone.localdate()
    fields = {**measure_media(), "database_bytes": database_bytes(), "b2_bytes": b2_bytes(values),
              "taken_at": timezone.now()}
    snapshot, _ = StorageSnapshot.objects.update_or_create(day=today, defaults=fields)
    if settings.ENVIRONMENT == "production" and not snapshot.warned and over_warning(growth(snapshot), values):
        _warn_admins(snapshot, growth(snapshot), values)
        StorageSnapshot.objects.filter(pk=snapshot.pk).update(warned=True)
        snapshot.warned = True
    return snapshot


def _warn_admins(snapshot, grew, values) -> None:
    """Email the Admins who chose "Media growth"."""
    from django.contrib.auth import get_user_model
    from django.template.loader import render_to_string
    from django.urls import reverse

    from mnvibe.moderation.notify import send_email, site_url

    change, days = grew
    admins = get_user_model().objects.filter(is_superuser=True, is_active=True,
                                             notification_settings__media_growth=True).exclude(email="")
    for admin in admins:
        body = render_to_string("core/email/media_growth.txt", {
            "user": admin, "grew": size(change), "days": days, "total": size(snapshot.media_bytes),
            "warning": values.media_growth_warning_gb,
            "largest": [(path, size(n)) for path, n in snapshot.largest[:10]],
            "site": site_url(), "storage_url": site_url(reverse("admin:core_storagesnapshot_changelist")),
        })
        send_email.enqueue(admin.email, "Media folder growing fast", body)


def snapshot_due() -> bool:
    """Today hasn't been measured, and no measuring is queued or running."""
    from django_tasks_db.models import DBTaskResult

    if StorageSnapshot.objects.filter(day=timezone.localdate()).exists():
        return False
    return not DBTaskResult.objects.filter(task_path="mnvibe.core.tasks.storage_snapshot",
                                           status__in=["READY", "RUNNING"]).exists()


# --- Ignoring worker jobs ---

#: Jobs marked running longer than this are emailed about by the hourly check (:func:`email_stuck`).
STUCK_AFTER_HOURS = 24


def ignore(jobs, who: str) -> int:
    """Take worker jobs off Site health's counts, keeping their records as they are. Returns how many were new."""
    already = set(IgnoredJob.objects.filter(job_id__in=jobs.values("id")).values_list("job_id", flat=True))
    fresh = [IgnoredJob(job_id=pk, ignored_by=who[:150]) for pk in jobs.values_list("id", flat=True)
             if pk not in already]
    IgnoredJob.objects.bulk_create(fresh)
    return len(fresh)


def unignore(jobs) -> int:
    return IgnoredJob.objects.filter(job_id__in=jobs.values("id")).delete()[0]


def email_stuck() -> list[str]:
    """Email the Admins who chose "Stuck job" about jobs marked running for over STUCK_AFTER_HOURS, once a job;
    the jobs themselves are left as they are. Returns a line about each newly found one."""
    from django_tasks_db.models import DBTaskResult

    stuck = DBTaskResult.objects.filter(
        status="RUNNING", started_at__lt=timezone.now() - timedelta(hours=STUCK_AFTER_HOURS)).exclude(
        id__in=StuckJobEmail.objects.values("job_id")).order_by("started_at")
    jobs = list(stuck)
    if not jobs:
        return []
    found = [_describe(job) for job in jobs]
    _tell_admins_stuck(found)
    StuckJobEmail.objects.bulk_create([StuckJobEmail(job_id=job.pk) for job in jobs])
    return found


def _describe(job) -> str:
    from .admin import TASK_NAMES

    args = (job.args_kwargs or {}).get("args") or []
    about = args[0] if args and isinstance(args[0], str) and job.task_path != "mnvibe.core.mail.deliver" else ""
    name = TASK_NAMES.get(job.task_path, job.task_path)
    started = f"started {timezone.localtime(job.started_at):%Y/%m/%d %H:%M}"
    return f"{name}{f' ({about})' if about else ''}, {started}"


def _tell_admins_stuck(lines: list[str]) -> None:
    from django.contrib.auth import get_user_model
    from django.template.loader import render_to_string
    from django.urls import reverse

    from mnvibe.moderation.notify import send_email, site_url

    admins = get_user_model().objects.filter(is_superuser=True, is_active=True,
                                             notification_settings__stuck_jobs=True).exclude(email="")
    count = len(lines)
    for admin in admins:
        body = render_to_string("core/email/jobs_stuck.txt", {
            "user": admin, "jobs": lines, "hours": STUCK_AFTER_HOURS, "environment": settings.ENVIRONMENT,
            "site": site_url(), "jobs_url": site_url(reverse("admin:core_backgroundjob_changelist")),
        })
        send_email.enqueue(admin.email, f"{count} background job{'s' * (count != 1)} stuck", body)


# --- Clearing old records ---

def clear_old() -> dict:
    """Delete job runs and finished worker tasks past KEEP_RUNS_DAYS and emails past KEEP_EMAILS_DAYS."""
    from django_tasks_db.models import DBTaskResult

    now = timezone.now()
    runs_before = now - timedelta(days=KEEP_RUNS_DAYS)
    return {
        "job runs": JobRun.objects.filter(started_at__lt=runs_before).delete()[0],
        "worker tasks": DBTaskResult.objects.filter(finished_at__lt=runs_before).delete()[0],
        "emails": SentEmail.objects.filter(queued_at__lt=now - timedelta(days=KEEP_EMAILS_DAYS)).delete()[0],
        "ignore marks": IgnoredJob.objects.exclude(job_id__in=DBTaskResult.objects.values("id")).delete()[0],
        "stuck job marks": StuckJobEmail.objects.exclude(job_id__in=DBTaskResult.objects.values("id")).delete()[0],
    }
