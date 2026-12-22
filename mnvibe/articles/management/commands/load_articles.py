from django.core.management.base import BaseCommand

from mnvibe.articles import seed


class Command(BaseCommand):
    help = "Add the packaged Stuff articles this database doesn't have yet (see mnvibe.articles.seed)."

    def handle(self, *args, **options):
        added = seed.load()
        self.stdout.write(f"Added {len(added)} article{'s' if len(added) != 1 else ''}"
                          + (f": {', '.join(added)}." if added else "."))
