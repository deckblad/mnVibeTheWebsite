from django.db import migrations, models


def carry_over(apps, schema_editor):
    """Members who had "Disable motion graphics" ticked get Off."""
    apps.get_model("accounts", "User").objects.filter(no_motion=True).update(motion="off")


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0013_user_no_motion"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="motion",
            field=models.CharField(choices=[("hard", "Hard Mode"), ("normal", "Normal"), ("off", "Off")],
                                   default="normal", max_length=6, verbose_name="Motion graphics"),
        ),
        migrations.RunPython(carry_over, migrations.RunPython.noop),
        migrations.RemoveField(model_name="user", name="no_motion"),
    ]
