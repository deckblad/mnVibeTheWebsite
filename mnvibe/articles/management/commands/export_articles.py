from django.core.management.base import BaseCommand, CommandError

from mnvibe.articles import seed


class Command(BaseCommand):
    help = ("Write these Stuff articles (by slug) to mnvibe/articles/seed/, replacing the package; with no slugs, the "
            "ones already packaged (see mnvibe.articles.seed).")

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="*")

    def handle(self, *args, slugs, **options):
        slugs = slugs or seed.packaged_slugs()
        if not slugs:
            raise CommandError("Name the articles to package by their slugs.")
        count = seed.export(slugs)
        self.stdout.write(f"Wrote {count} article{'s' if count != 1 else ''} to {seed.FOLDER}.")
