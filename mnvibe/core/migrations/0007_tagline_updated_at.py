import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0006_just_announced_per_page")]

    operations = [
        migrations.AddField(
            model_name="tagline",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="tagline",
            name="text",
            field=models.CharField(max_length=255, verbose_name="Tagline"),
        ),
    ]
