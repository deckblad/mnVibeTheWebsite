"""Prices become a list of lines ("Presale: $15", "Day of: $20")."""

import django.db.models.deletion
from django.db import migrations, models


def to_rows(apps, schema_editor):
    Event = apps.get_model("events", "Event")
    EventPrice = apps.get_model("events", "EventPrice")
    rows = [
        EventPrice(event_id=e.pk, amount=e.price, description=e.price_note[:100], order=1)
        for e in Event.objects.exclude(price__isnull=True, price_note="")
    ]
    EventPrice.objects.bulk_create(rows)


def from_rows(apps, schema_editor):
    EventPrice = apps.get_model("events", "EventPrice")
    for row in EventPrice.objects.order_by("-order"):  # the first line wins
        row.event.price, row.event.price_note = row.amount, row.description
        row.event.save(update_fields=["price", "price_note"])


class Migration(migrations.Migration):
    dependencies = [("events", "0002_alter_event_flyer")]

    operations = [
        migrations.CreateModel(
            name="EventPrice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("order", models.PositiveSmallIntegerField(default=0)),
                ("amount", models.DecimalField(blank=True, decimal_places=2, max_digits=7, null=True)),
                ("description", models.CharField(blank=True, help_text='e.g. "Presale", "Day of".', max_length=100)),
                ("event", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="prices", to="events.event")),
            ],
            options={"ordering": ["order"]},
        ),
        migrations.RunPython(to_rows, from_rows),
        migrations.RemoveField(model_name="event", name="price"),
        migrations.RemoveField(model_name="event", name="price_note"),
    ]
