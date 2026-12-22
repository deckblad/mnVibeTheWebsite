"""Run the site's regular jobs, forever. The ``scheduler`` container's command.

    python manage.py run_scheduler

Every hour: create the next dates of repeating shows (``extend_series``),
delete abandoned uploads (``clear_pending_uploads``) and send the daily
review-queue summaries when it's time (``send_moderation_summaries``), the My Feed emails
on Mondays (``send_my_feed_emails``), publish held new content whose hold is over
(``release_held``; the worker normally does it as each hold ends) and back
the database and media up after 4 am (``back_up``), and delete old rows from the back
office's Problems list (``clear_problems``). Each job is safe
to run at any time, so a missed or repeated hour does no harm.
"""

import logging
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import close_old_connections

log = logging.getLogger(__name__)

JOBS = ["extend_series", "clear_pending_uploads", "send_moderation_summaries", "send_my_feed_emails", "release_held",
        "back_up", "clear_problems"]
EVERY_SECONDS = 60 * 60


class Command(BaseCommand):
    help = "Run the hourly jobs forever (the scheduler container)."

    def handle(self, *args, **options):
        while True:
            for job in JOBS:
                close_old_connections()
                try:
                    call_command(job)
                except Exception:
                    log.exception("scheduled job %s failed", job)
            time.sleep(EVERY_SECONDS)
