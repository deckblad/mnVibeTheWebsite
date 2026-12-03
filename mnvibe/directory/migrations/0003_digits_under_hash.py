"""Entries starting with a digit now file under "#" instead of their digit."""

from django.db import migrations

MODELS = ("Artist", "Venue", "Promoter", "Label")


def digits_to_hash(apps, schema_editor):
    for name in MODELS:
        apps.get_model("directory", name).objects.filter(index_letter__regex=r"^[0-9]$").update(index_letter="#")


class Migration(migrations.Migration):
    dependencies = [("directory", "0002_alter_artist_image_alter_label_image_and_more")]
    operations = [migrations.RunPython(digits_to_hash, migrations.RunPython.noop)]
