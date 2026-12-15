"""Splits posting from having an account, and article writing from posting.

* Contributor used to mean "writes articles (and publishes directly)".
  That's now Writer, so every old Contributor becomes a Writer.
* Contributor now means "may post", which User, Trusted and Contributor
  all allowed before, so everyone holding any of them becomes one.

Nobody gains or loses anything they could do. Members with no role stay
blocked. No "Role change" emails go out.
"""

from django.db import migrations


def split(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("accounts", "User")
    contributor = Group.objects.get_or_create(name="Contributor")[0]
    writer = Group.objects.get_or_create(name="Writer")[0]
    writer.user_set.add(*User.objects.filter(groups=contributor))
    contributor.user_set.add(*User.objects.filter(groups__name__in=["User", "Trusted", "Contributor"]).distinct())


def join(apps, schema_editor):
    """Back to before: Writers are Contributors again. Members who only
    posted as Contributors keep posting with the User role."""
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("accounts", "User")
    contributor = Group.objects.get_or_create(name="Contributor")[0]
    writers = list(User.objects.filter(groups__name="Writer"))
    contributor.user_set.set(writers)
    Group.objects.filter(name="Writer").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0017_application"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [migrations.RunPython(split, join)]
