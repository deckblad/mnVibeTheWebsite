from django.core.management.base import BaseCommand

from mnvibe.network import seed


class Command(BaseCommand):
    help = "Write this database's Network links to mnvibe/network/seed/ (see mnvibe.network.seed)."

    def handle(self, *args, **options):
        count = seed.export()
        self.stdout.write(f"Wrote {count} link{'s' if count != 1 else ''} to {seed.FOLDER}.")
