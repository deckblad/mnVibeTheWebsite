"""Applications to post become cases (mnvibe.cases), so the Application table goes, and the two case emails
are added to Notifications.

Decided 2026-12-23, when production had no applications, so none are carried over. In case one was sent since,
this stops (and changes nothing) if any application from a real member is still there; mock members'
(manage.py mock_data, usernames starting "mock-") are dropped with the table.
"""

from django.db import migrations, models


def no_real_applications(apps, schema_editor):
    Application = apps.get_model("accounts", "Application")
    real = Application.objects.exclude(user__username__startswith="mock-")
    if real.exists():
        raise RuntimeError(
            f"{real.count()} application(s) to post would be lost: carry them over to cases before migrating. "
            "Nothing was changed.")


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0024_site_health_notifications'),
    ]

    operations = [
        migrations.RunPython(no_real_applications, migrations.RunPython.noop),
        migrations.AddField(
            model_name='notifications',
            name='case_replies',
            field=models.BooleanField(default=False, verbose_name='Case reply'),
        ),
        migrations.AddField(
            model_name='notifications',
            name='cases',
            field=models.CharField(choices=[('none', 'None'), ('each', 'Live'), ('daily', 'Digest')], default='none', max_length=5, verbose_name='Cases'),
        ),
        migrations.DeleteModel(
            name='Application',
        ),
    ]
