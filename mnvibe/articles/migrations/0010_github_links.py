from django.db import migrations

OLD = "https://github.com/deckblad/mnVibeTheWebsite"
NEW = "https://github.com/mnVibe/mnVibeTheWebsite"


def forwards(apps, schema_editor):
    Article = apps.get_model("articles", "Article")
    for article in Article.objects.filter(body__contains=OLD):
        article.body = article.body.replace(OLD, NEW)
        article.save(update_fields=["body"])


class Migration(migrations.Migration):
    dependencies = [("articles", "0009_sync_help_and_guidelines")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
