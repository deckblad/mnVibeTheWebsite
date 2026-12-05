"""PostgreSQL extensions for site search: close spellings (pg_trgm) and
ignoring accents (unaccent). See mnvibe.core.search."""

from django.contrib.postgres.operations import TrigramExtension, UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [TrigramExtension(), UnaccentExtension()]
