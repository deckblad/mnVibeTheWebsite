"""Brings the Help article on sites set up before 2026-12-13 up to the saved text (0005_help_article.BODY).

A one-off before v1.0.0: after launch the live site's Help article is the one that counts, and saved text no longer
replaces it."""

from importlib import import_module

from django.db import migrations

BODY = import_module("mnvibe.articles.migrations.0005_help_article").BODY


def update(apps, schema_editor):
    apps.get_model("articles", "Article").objects.filter(page="help").update(body=BODY)


class Migration(migrations.Migration):
    dependencies = [("articles", "0005_help_article")]
    operations = [migrations.RunPython(update, migrations.RunPython.noop)]
