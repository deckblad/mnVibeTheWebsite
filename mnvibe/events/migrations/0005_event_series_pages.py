import datetime

import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    """Series get their own page (slug) and a required last date. No series
    existed yet, so the placeholder defaults are never used."""

    dependencies = [("events", "0004_remove_lineup_set_time_note")]

    operations = [
        migrations.RemoveField(model_name="eventseries", name="template"),
        migrations.AddField(
            model_name="eventseries", name="slug",
            field=models.SlugField(default="", max_length=100, unique=True), preserve_default=False,
        ),
        migrations.AddField(
            model_name="eventseries", name="created_at",
            field=models.DateTimeField(default=django.utils.timezone.now, editable=False),
        ),
        migrations.AlterField(
            model_name="eventseries", name="rrule",
            field=models.CharField(help_text='iCalendar rule, e.g. "FREQ=MONTHLY;BYDAY=+2SA". Built by the form.', max_length=500),
        ),
        migrations.AlterField(
            model_name="eventseries", name="first_start",
            field=models.DateTimeField(help_text="Start of the date the current rule counts from."),
        ),
        migrations.AlterField(
            model_name="eventseries", name="duration",
            field=models.DurationField(default=datetime.timedelta(hours=4)), preserve_default=False,
        ),
        migrations.AlterField(
            model_name="eventseries", name="until",
            field=models.DateField(default=datetime.date(2000, 1, 1), help_text="Last possible date."),
            preserve_default=False,
        ),
    ]
