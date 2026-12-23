"""Run the site's regular jobs, forever. The ``scheduler`` container's command.

    python manage.py run_scheduler

Every hour: create the next dates of repeating shows (``extend_series``),
delete abandoned uploads (``clear_pending_uploads``) and send the daily
review-queue summaries when it's time (``send_moderation_summaries``), the My Feed emails
on Mondays (``send_my_feed_emails``), publish held new content whose hold is over
(``release_held``; the worker normally does it as each hold ends) and back
the database and media up after 4 am (``back_up``), and delete old rows from the back
office's Problems list (``clear_problems``), measure the site's storage once a day
(``check_storage``) and delete old job runs, worker tasks and logged emails
(``clear_old_records``). Each job is safe to run at any time, so a missed or
repeated hour does no harm.

Each run is recorded for the back office's Scheduled job runs, with what it
printed; the scheduler also leaves a heartbeat, and queues one for the worker,
for Site health (mnvibe/core/health.py).
"""

import io
import logging
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

log = logging.getLogger(__name__)

JOBS = ["extend_series", "clear_pending_uploads", "send_moderation_summaries", "send_my_feed_emails", "release_held",
        "back_up", "clear_problems", "check_storage", "clear_old_records"]
EVERY_SECONDS = 60 * 60


class Command(BaseCommand):
    help = "Run the hourly jobs forever (the scheduler container)."

    def handle(self, *args, **options):
        while True:
            self.run_once()
            time.sleep(EVERY_SECONDS)

    def run_once(self):
        from mnvibe.core import health
        from mnvibe.core.models import JobRun
        from mnvibe.core.tasks import heartbeat

        for job in JOBS:
            close_old_connections()
            started, out, ok = timezone.now(), io.StringIO(), True
            try:
                call_command(job, stdout=out, stderr=out)
            except Exception as error:
                log.exception("scheduled job %s failed", job)
                out.write(f"{type(error).__name__}: {error}")
                ok = False
            try:
                JobRun.objects.create(job=job, started_at=started, finished_at=timezone.now(), ok=ok,
                                      output=out.getvalue().strip()[:5000])
            except Exception:
                log.exception("couldn't record the run of %s", job)
        try:
            health.beat("scheduler")
            heartbeat.enqueue()
        except Exception:
            log.exception("couldn't leave the heartbeats")
