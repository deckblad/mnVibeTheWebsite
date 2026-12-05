"""Split "published or rejected" into two choices; clearer queue wording.
Members who had the old box ticked get both new ones."""

from django.db import migrations, models


def copy_choice(apps, schema_editor):
    Notifications = apps.get_model("accounts", "Notifications")
    Notifications.objects.filter(published=True).update(rejected=True)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0005_notifications_summary_sent_on")]

    operations = [
        migrations.RenameField("notifications", "decisions", "published"),
        migrations.AlterField(
            "notifications", "published",
            models.BooleanField(default=False, verbose_name="Published"),
        ),
        migrations.AddField(
            "notifications", "rejected",
            models.BooleanField(default=False, verbose_name="Rejected"),
        ),
        migrations.RunPython(copy_choice, migrations.RunPython.noop),
        migrations.AlterField(
            "notifications", "queue",
            models.CharField(
                choices=[("none", "None"), ("each", "Live"),
                         ("daily", "Digest")],
                default="none", max_length=5, verbose_name="Moderation queue",
            ),
        ),
    ]
