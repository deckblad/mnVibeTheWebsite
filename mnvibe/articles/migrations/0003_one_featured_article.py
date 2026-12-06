from django.db import migrations, models


def keep_newest_featured(apps, schema_editor):
    """Before the constraint: if several articles are featured, keep only the newest."""
    Article = apps.get_model("articles", "Article")
    featured = Article.objects.filter(featured=True).order_by("-published_at", "-pk")
    newest = featured.first()
    if newest:
        featured.exclude(pk=newest.pk).update(featured=False)


class Migration(migrations.Migration):

    dependencies = [
        ("articles", "0002_alter_article_image"),
    ]

    operations = [
        migrations.RunPython(keep_newest_featured, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="article",
            constraint=models.UniqueConstraint(condition=models.Q(featured=True), fields=["featured"], name="one_featured_article"),
        ),
    ]
