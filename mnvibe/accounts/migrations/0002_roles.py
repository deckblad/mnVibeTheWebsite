"""Site roles become groups, replacing the old trust level.

* superusers: Admin (the superuser flag; no group needed)
* other staff: Moderator
* every account not marked restricted: User
* imported Drupal accounts and accounts marked trusted: Trusted

The next migration removes the trust level.
"""

from django.db import migrations

GROUPS = ("User", "Trusted", "Contributor", "Moderator")


def to_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("accounts", "User")
    group = {name: Group.objects.get_or_create(name=name)[0] for name in GROUPS}
    for user in User.objects.filter(is_superuser=False):
        names = []
        if user.trust_level != "restricted":
            names.append("User")
        if user.legacy_uid is not None or user.trust_level == "trusted":
            names.append("Trusted")
        if user.is_staff:
            names.append("Moderator")
        user.groups.add(*(group[n] for n in names))


def back_to_trust(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    for user in User.objects.all():
        held = set(user.groups.values_list("name", flat=True))
        user.trust_level = "trusted" if "Trusted" in held else "new" if "User" in held else "restricted"
        user.save(update_fields=["trust_level"])


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [migrations.RunPython(to_groups, back_to_trust)]
