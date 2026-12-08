"""Encrypt authenticator app secrets and recovery code seeds stored before
encryption was switched on (mnvibe/accounts/two_factor.py)."""

from django.db import migrations


def encrypt_existing(apps, schema_editor):
    from mnvibe.accounts.two_factor import encrypted, fernet

    box = fernet()
    for authenticator in apps.get_model("mfa", "Authenticator").objects.all():
        data = dict(authenticator.data)
        for key in ("secret", "seed"):
            if isinstance(data.get(key), str) and not encrypted(data[key]):
                data[key] = box.encrypt(data[key].encode()).decode()
        if isinstance(data.get("migrated_codes"), list):
            data["migrated_codes"] = [c if encrypted(c) else box.encrypt(c.encode()).decode()
                                      for c in data["migrated_codes"]]
        if data != authenticator.data:
            authenticator.data = data
            authenticator.save(update_fields=["data"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0010_single_owner"), ("mfa", "0003_authenticator_type_uniq")]
    operations = [migrations.RunPython(encrypt_existing, migrations.RunPython.noop)]
