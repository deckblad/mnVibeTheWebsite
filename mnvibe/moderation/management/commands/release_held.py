"""Publish new content whose 24-hour hold is over (see mnvibe.moderation.holds).

    python manage.py release_held

The worker publishes each item as its hold ends; the scheduler runs this every hour too, to catch any it missed.
"""

from django.core.management.base import BaseCommand

from mnvibe.moderation import holds


class Command(BaseCommand):
    help = "Publish held new content whose hold is over."

    def handle(self, *args, **options):
        released = holds.release_due()
        if released:
            self.stdout.write(f"Published {released} held item{'' if released == 1 else 's'}.")
