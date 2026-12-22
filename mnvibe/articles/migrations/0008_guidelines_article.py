"""The Submission Guidelines article: its own page at /guidelines, linked at the top of every add form. Starts empty;
its text is written on the site with the article editor."""

from django.db import migrations, models
from django.utils import timezone


def add(apps, schema_editor):
    Article = apps.get_model("articles", "Article")
    if Article.objects.filter(page="guidelines").exists():
        return
    slug, n = "guidelines", 1
    while Article.objects.filter(slug=slug).exists():
        n += 1
        slug = f"guidelines-{n}"
    Article.objects.create(title="Submission Guidelines", slug=slug, page="guidelines", body="",
                           status="published", published_at=timezone.now())


def remove(apps, schema_editor):
    apps.get_model("articles", "Article").objects.filter(page="guidelines").delete()


class Migration(migrations.Migration):
    dependencies = [("articles", "0007_help_review_and_wait")]
    operations = [
        migrations.AlterField(
            model_name="article",
            name="page",
            field=models.CharField(blank=True, choices=[("help", "Help"), ("guidelines", "Submission Guidelines")],
                                   editable=False, max_length=20),
        ),
        migrations.RunPython(add, remove),
    ]
