from django.core.management.base import BaseCommand

from mnvibe.network import seed


class Command(BaseCommand):
    help = "Add the packaged Network links this database doesn't have yet (see mnvibe.network.seed)."

    def handle(self, *args, **options):
        added = seed.load()
        self.stdout.write(f"Added {len(added)} Network link{'s' if len(added) != 1 else ''}"
                          + (f": {', '.join(added)}." if added else "."))
