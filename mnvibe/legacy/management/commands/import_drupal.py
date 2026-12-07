"""Import content from a legacy Drupal 10 mysqldump.

    python manage.py import_drupal path/to/dump.sql.gz \
        --exclusions .ignored/migration-exclusions.toml

Reads the dump file directly (no MySQL server needed). Safe to re-run: rows
are matched on their legacy ids and updated in place. See
mnvibe/legacy/importer.py for the steps and docs/migration.md for the field
mapping.

Private, site-specific decisions (accounts or items left out and who
inherits their content) live in the exclusions file, which is kept out of
the public repository. Format::

    [users]
    skip = [<uid>, ...]                   # accounts not imported
    reassign = { <from_uid> = <to_uid> }  # kept content gets a new owner

    [content]
    skip_nids = [<nid>, ...]                     # individual items
    skip_owned_by = { <uid> = ["event", ...] }   # all items of these types by a user
    skip_title_patterns = { event = ["..."] }    # case-insensitive substrings

    [sort_names]
    <nid> = "Sort Name"                          # override the seeded A-Z sort name

Unpublished content is never imported. Skipped items leave no trace: their
old URLs return the ordinary 404. Pictures and audio are linked by path; the
files themselves are copied into the media folder separately (see
docs/migration.md, cut-over checklist).
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from mnvibe.legacy.importer import DrupalImporter, Exclusions


class _DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Import content from a legacy Drupal mysqldump (.sql or .sql.gz)."

    def add_arguments(self, parser):
        parser.add_argument("dump", help="Path to the mysqldump file.")
        parser.add_argument("--exclusions", help="Path to the private exclusions TOML file.")
        parser.add_argument("--dry-run", action="store_true", help="Run everything, then roll back.")

    def handle(self, *args, dump, exclusions, dry_run, **options):
        try:
            ex = Exclusions.load(exclusions)
        except FileNotFoundError as e:
            raise CommandError(f"Exclusions file not found: {e.filename}")
        importer = DrupalImporter(dump, ex, log=self.stdout.write)
        try:
            with transaction.atomic():
                importer.run()
                if dry_run:
                    raise _DryRun
        except _DryRun:
            self.stdout.write(self.style.WARNING("Dry run: all changes rolled back."))

        self.stdout.write("")
        for key, value in sorted(importer.stats.items()):
            self.stdout.write(f"  {key:32} {value}")
        if importer.warnings:
            self.stdout.write(self.style.WARNING(f"\n{len(importer.warnings)} warnings:"))
            for w in importer.warnings:
                self.stdout.write(f"  - {w}")
        unresolved = importer.stats.get("verify: unresolved", 0)
        style = self.style.SUCCESS if not unresolved else self.style.ERROR
        self.stdout.write(style(f"\nDone. Unresolved legacy URLs: {unresolved}"))
