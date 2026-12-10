from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0014_user_motion"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="bpm",
            field=models.PositiveSmallIntegerField(choices=[(n, str(n)) for n in range(210, 79, -10)], default=130,
                                                   verbose_name="BPM"),
        ),
    ]
