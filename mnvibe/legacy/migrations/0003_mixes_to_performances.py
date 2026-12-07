"""The Performances list moved from /mixes to /performances (the old site had both, /performances redirecting):
now /mixes redirects to /performances."""

from django.db import migrations


def forwards(apps, schema_editor):
    LegacyPath = apps.get_model("legacy", "LegacyPath")
    if LegacyPath.objects.filter(path="/performances").delete()[0]:  # only where the old site was imported
        LegacyPath.objects.update_or_create(path="/mixes", defaults={"target": "/performances"})


def backwards(apps, schema_editor):
    LegacyPath = apps.get_model("legacy", "LegacyPath")
    if LegacyPath.objects.filter(path="/mixes").delete()[0]:
        LegacyPath.objects.update_or_create(path="/performances", defaults={"target": "/mixes"})


class Migration(migrations.Migration):
    dependencies = [("legacy", "0002_files_address")]

    operations = [migrations.RunPython(forwards, backwards)]
