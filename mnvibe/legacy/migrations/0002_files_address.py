"""Pictures in imported text pointed at the old site's /sites/default/files/; uploaded files now live under /files/."""

import re

from django.db import migrations

OLD = re.compile(r"(?:https?://(?:www\.)?mnvibe\.com)?/sites/default/files/")
MODELS = [("events", "Event"), ("directory", "Artist"), ("directory", "Venue"), ("directory", "Promoter"),
          ("directory", "Label"), ("releases", "Release"), ("articles", "Article")]


def forwards(apps, schema_editor):
    for app, name in MODELS:
        model = apps.get_model(app, name)
        fields = [f for f in ("body", "summary") if any(x.name == f for x in model._meta.fields)]
        for field in fields:
            for obj in model.objects.filter(**{f"{field}__contains": "/sites/default/files/"}):
                setattr(obj, field, OLD.sub("/files/", getattr(obj, field)))
                obj.save(update_fields=[field])


class Migration(migrations.Migration):
    dependencies = [
        ("legacy", "0001_initial"),
        ("events", "0006_event_series_date"),
        ("directory", "0005_index_letter_editable"),
        ("releases", "0003_alter_release_embed_url"),
        ("articles", "0003_one_featured_article"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
