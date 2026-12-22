"""Adds the review and 24-hour wait bullets to the Help article's General guidelines (0005_help_article.BODY has
them too, for new installs). Only where they aren't there yet, and nothing else in the article changes."""

from django.db import migrations

GENERAL = "<h3>General</h3>\n<ul>\n"
BULLETS = '<li>New members’ posts are reviewed by a moderator before they appear on the site. Once enough of your posts have been published, you may be allowed to publish outright.</li>\n<li>New shows, media, artists, venues, promoters and labels appear on the site 24 hours after your last change to them, even if a moderator publishes them sooner. Changing one again starts its 24 hours over. You can add up to 5 new shows and media items an hour.</li>\n'


def add(apps, schema_editor):
    for article in apps.get_model("articles", "Article").objects.filter(page="help"):
        if "24 hours after your last change" not in article.body and GENERAL in article.body:
            article.body = article.body.replace(GENERAL, GENERAL + BULLETS, 1)
            article.save(update_fields=["body"])


class Migration(migrations.Migration):
    dependencies = [("articles", "0006_help_article_text")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
