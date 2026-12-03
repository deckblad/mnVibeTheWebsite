"""Make missing resized copies of every image.

    python manage.py make_thumbnails          # queue jobs for the worker
    python manage.py make_thumbnails --now    # do it here and now, with progress

Images that already have their copies are skipped, so it's safe to re-run.
"""

from django.core.management.base import BaseCommand

from mnvibe.core import thumbnails
from mnvibe.core.tasks import make_thumbnails


class Command(BaseCommand):
    help = "Make missing resized copies (thumbnails) of all images."

    def add_arguments(self, parser):
        parser.add_argument("--now", action="store_true", help="Process here instead of queueing for the worker.")

    def handle(self, *args, now=False, **options):
        names = sorted(set(thumbnails.all_image_names()))
        if not now:
            for name in names:
                make_thumbnails.enqueue(name)
            self.stdout.write(f"Queued {len(names)} images for the worker.")
            return
        made = 0
        for i, name in enumerate(names, 1):
            made += len(thumbnails.make(name))
            if i % 100 == 0 or i == len(names):
                self.stdout.write(f"  {i}/{len(names)} images checked, {made} copies made")
        self.stdout.write(self.style.SUCCESS(f"Done: {made} copies made."))
