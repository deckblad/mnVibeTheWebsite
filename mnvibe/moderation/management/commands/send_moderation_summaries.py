"""Email the daily review-queue summary to moderators who chose it.

    python manage.py send_moderation_summaries

Run every hour by the scheduler; it sends once a day, after the summary
hour in Site settings (see mnvibe.moderation.notify), so a missed or
repeated hour does no harm.
"""

from django.core.management.base import BaseCommand

from mnvibe.moderation import notify


class Command(BaseCommand):
    help = "Send today's review-queue summaries (once a day, after the hour in Site settings)."

    def handle(self, *args, **options):
        sent = notify.send_daily_summaries()
        if sent:
            self.stdout.write(f"Sent {sent} summar{'y' if sent == 1 else 'ies'}.")
