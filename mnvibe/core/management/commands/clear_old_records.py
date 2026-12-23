"""Email the Admins who chose "Stuck job" about worker jobs marked running for over 24 hours, and delete the
scheduler's job runs and the worker's finished tasks after 30 days, and the email log after 90
(mnvibe/core/health.py). Hourly, from run_scheduler."""

from django.core.management.base import BaseCommand

from mnvibe.core import health


class Command(BaseCommand):
    help = "Email about stuck worker jobs; delete old job runs, worker tasks and logged emails."

    def handle(self, *args, **options):
        for line in health.email_stuck():
            self.stdout.write(f"Stuck over {health.STUCK_AFTER_HOURS} hours: {line}.")
        gone = {what: count for what, count in health.clear_old().items() if count}
        if gone:
            self.stdout.write("Deleted " + ", ".join(f"{count} {what}" for what, count in gone.items()) + ".")
