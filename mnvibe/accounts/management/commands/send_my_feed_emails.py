"""Email My Feed to members who chose it (Account > Notifications).

    python manage.py send_my_feed_emails

Run every hour by the scheduler; on Mondays from 4am Central it sends each member's once that day (Monthly: only the
month's first Monday), so a missed or repeated hour does no harm. See mnvibe.accounts.digest.
"""

from django.core.management.base import BaseCommand

from mnvibe.accounts import digest


class Command(BaseCommand):
    help = "Send the My Feed emails that are due (Mondays from 4am; Monthly on the first Monday)."

    def handle(self, *args, **options):
        sent = digest.send_all()
        if sent:
            self.stdout.write(f"Sent {sent} My Feed email{'' if sent == 1 else 's'}.")
