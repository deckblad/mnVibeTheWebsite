"""Back up the database (to Backblaze B2 and the NAS) and the media files
(to B2). See mnvibe.core.backups.

    python manage.py back_up          # once a day, after 4 am (the scheduler, hourly)
    python manage.py back_up --now    # the database now; the media copy queued for the worker
    python manage.py back_up --media  # copy the media here and now (it can take hours)
"""

from django.core.management.base import BaseCommand, CommandError

from mnvibe.core import backups
from mnvibe.core.models import site_settings


class Command(BaseCommand):
    help = "Back up the database and media (once a day after 4 am, or --now, or --media)."

    def add_arguments(self, parser):
        parser.add_argument("--now", action="store_true", help="Back up now, whatever the time.")
        parser.add_argument("--media", action="store_true", help="Copy the media to B2 here and now.")

    def handle(self, *args, now, media, **options):
        if media:
            if not backups.media_wanted(site_settings()):
                raise CommandError("No media backup here: B2 isn't set up, or this isn't production.")
            self.stdout.write(backups.run_media() or site_settings().media_backup_status)
            return
        try:
            summary = backups.run() if now else backups.run_if_due()
        except backups.NotConfigured as error:
            raise CommandError(str(error)) from error
        finally:
            # The media copy is queued even when the database backup failed.
            if now and backups.media_wanted(site_settings()):
                backups.back_up_media.enqueue(force=True)
            else:
                backups.media_if_due()
        if summary:
            self.stdout.write(summary)
