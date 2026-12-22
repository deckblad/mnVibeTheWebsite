"""Gives published items approved by a moderator the announced time (published_at) that approving failed to save
before 2026-12-21: when their submission was approved. Items with no approval on record are left as they are (a
repeating show's later dates take their series' time anyway)."""

from django.db import migrations

MODELS = [("directory", "Artist"), ("directory", "Label"), ("directory", "Promoter"), ("directory", "Venue"),
          ("events", "Event"), ("releases", "Release"), ("articles", "Article")]


def backfill(apps, schema_editor):
    ContentType = apps.get_model("contenttypes", "ContentType")
    Change = apps.get_model("moderation", "Change")
    for app_label, name in MODELS:
        model = apps.get_model(app_label, name)
        content_type = ContentType.objects.filter(app_label=app_label, model=name.lower()).first()
        if content_type is None:
            continue
        for item in model.objects.filter(status="published", published_at__isnull=True):
            change = (Change.objects.filter(content_type=content_type, object_id=item.pk, action="create",
                                            submission__state="approved", submission__reviewed_at__isnull=False)
                      .order_by("submission__reviewed_at").select_related("submission").first())
            if change is not None:
                model.objects.filter(pk=item.pk).update(published_at=change.submission.reviewed_at)


class Migration(migrations.Migration):
    dependencies = [
        ("moderation", "0005_content_hold"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("directory", "0005_index_letter_editable"),
        ("events", "0006_event_series_date"),
        ("releases", "0004_remove_released_on"),
        ("articles", "0007_help_review_and_wait"),
    ]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
