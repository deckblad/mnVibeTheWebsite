"""Clean existing rich text once with the current cleaner: empty space at the
start and end of descriptions and summaries goes, and summaries are sanitized
like bodies."""

from django.db import migrations

FIELDS = {
    ("articles", "Article"): ["body", "summary"],
    ("directory", "Artist"): ["body"],
    ("directory", "Label"): ["body"],
    ("directory", "Promoter"): ["body"],
    ("directory", "Venue"): ["body"],
    ("events", "Event"): ["body"],
    ("releases", "Release"): ["body"],
}


def tidy(apps, schema_editor):
    from mnvibe.core.html import clean_html

    for (app, name), fields in FIELDS.items():
        model = apps.get_model(app, name)
        changed = []
        for row in model.objects.only("pk", *fields).iterator():
            dirty = False
            for field in fields:
                before = getattr(row, field) or ""
                after = clean_html(before)
                if after != before:
                    setattr(row, field, after)
                    dirty = True
            if dirty:
                changed.append(row)
        model.objects.bulk_update(changed, fields, batch_size=500)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_home_articles"),
        ("articles", "0002_alter_article_image"),
        ("directory", "0005_index_letter_editable"),
        ("events", "0006_event_series_date"),
        ("releases", "0003_alter_release_embed_url"),
    ]

    operations = [migrations.RunPython(tidy, migrations.RunPython.noop)]
