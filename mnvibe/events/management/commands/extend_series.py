"""Keep the next few dates of every repeating show created.

    python manage.py extend_series

Run every hour by the ``scheduler`` container (``run_scheduler``), and
whenever a series is saved. Safe to run any time.
"""

from django.core.management.base import BaseCommand

from mnvibe.events import series


class Command(BaseCommand):
    help = f"Create the next {series.AHEAD} dates of every repeating show that hasn't ended."

    def handle(self, *args, **options):
        self.stdout.write(f"Checked {series.extend_all()} repeating shows.")
