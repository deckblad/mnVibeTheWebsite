from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from mnvibe.articles import pages_sync


class Command(BaseCommand):
    help = ("Help and Submission Guidelines from mnvibe/articles/site_pages (see mnvibe.articles.pages_sync): "
            "load them into this database, or --save them from it (dev), or --check for differences.")

    def add_arguments(self, parser):
        parser.add_argument("--save", action="store_true", help="Write this database's pages to the files.")
        parser.add_argument("--check", action="store_true", help="Fail if this database differs from the files.")
        parser.add_argument("--force", action="store_true", help="Load on dev too (dev's are the source).")

    def handle(self, *args, save=False, check=False, force=False, **options):
        if save:
            for warning in pages_sync.save():
                self.stderr.write(self.style.WARNING(warning))
            self.stdout.write("Saved Help and Submission Guidelines to mnvibe/articles/site_pages.")
            return
        if check:
            different = pages_sync.differences()
            if different:
                raise CommandError(f"Not saved yet: {', '.join(different)}. Run manage.py site_pages --save "
                                   "and commit the files.")
            self.stdout.write("Help and Submission Guidelines match the saved files.")
            return
        if getattr(settings, "ENVIRONMENT", "") == "dev" and not force:
            raise CommandError("Dev's pages are the source: --save them instead (or --force to load the files).")
        changed = pages_sync.load()
        self.stdout.write(f"Updated: {', '.join(changed)}." if changed else "Help and Submission Guidelines are current.")
