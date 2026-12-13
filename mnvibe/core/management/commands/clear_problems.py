"""Delete rows of the back office's Problems list not seen for 90 days (mnvibe/core/problems.py). Hourly, from
run_scheduler."""

from django.core.management.base import BaseCommand

from mnvibe.core import problems


class Command(BaseCommand):
    help = "Delete Problems rows not seen for 90 days."

    def handle(self, *args, **options):
        gone = problems.clear_old()
        if gone:
            self.stdout.write(f"Deleted {gone} old problems.")
