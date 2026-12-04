"""Delete uploads whose form was never saved, once they're over a day old.

    python manage.py clear_pending_uploads

This also happens on its own whenever someone starts a new upload.
"""

from django.core.management.base import BaseCommand

from mnvibe.editing import uploads


class Command(BaseCommand):
    help = "Delete abandoned uploads (in media/pending/) more than a day old."

    def handle(self, *args, **options):
        self.stdout.write(f"Deleted {uploads.clear_expired()} abandoned uploads.")
