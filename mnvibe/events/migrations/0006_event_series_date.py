from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0005_event_series_pages")]

    operations = [
        migrations.AddField(
            model_name="event", name="series_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
