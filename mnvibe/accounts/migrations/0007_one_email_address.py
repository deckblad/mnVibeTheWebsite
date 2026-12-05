"""One email address per account: drop any extra (non-main) addresses.
Members who have a main address keep only that one."""

from django.db import migrations


def keep_main_address(apps, schema_editor):
    EmailAddress = apps.get_model("account", "EmailAddress")
    with_main = EmailAddress.objects.filter(primary=True).values("user_id")
    EmailAddress.objects.filter(primary=False, user_id__in=with_main).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0006_notifications_published_rejected"),
        ("account", "0009_emailaddress_unique_primary_email"),
    ]

    operations = [migrations.RunPython(keep_main_address, migrations.RunPython.noop)]
