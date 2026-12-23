"""Queue today's storage snapshot for the worker, once a day (mnvibe/core/health.py). Hourly, from run_scheduler.

    python manage.py check_storage          # once a day
    python manage.py check_storage --now    # measure here and now, even if it's been done today
"""

from django.core.management.base import BaseCommand

from mnvibe.core import health
from mnvibe.core.tasks import storage_snapshot


class Command(BaseCommand):
    help = "Measure the site's storage once a day (or --now, here and now)."

    def add_arguments(self, parser):
        parser.add_argument("--now", action="store_true", help="Measure here and now.")

    def handle(self, *args, now, **options):
        if now:
            snapshot = health.take_snapshot()
            self.stdout.write(f"Media {health.size(snapshot.media_bytes)} in {snapshot.media_files} files, "
                              f"database {health.size(snapshot.database_bytes)}, B2 {health.size(snapshot.b2_bytes)}.")
        elif health.snapshot_due():
            storage_snapshot.enqueue()
            self.stdout.write("Queued today's storage snapshot.")
