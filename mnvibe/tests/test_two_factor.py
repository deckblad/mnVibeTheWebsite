"""Two-factor sign-in, required for Moderators and Admins, and the back
office on its own home-network address."""

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.core.management import call_command

from mnvibe.accounts import roles
from mnvibe.accounts.models import User

pytestmark = pytest.mark.django_db
PASSWORD = "purple tractor dances slowly"


def member(username, *role_names, **extra):
    user = User.objects.create_user(username, f"{username}@example.com", PASSWORD, **extra)
    EmailAddress.objects.create(user=user, email=user.email, verified=True, primary=True)
    roles.give(user, roles.USER, *role_names)
    return user


def app(user):
    return Authenticator.objects.create(user=user, type=Authenticator.Type.TOTP, data={"secret": "x"})


def test_members_choose_whether_to_use_two_factor(client):
    client.force_login(member("ann"))
    assert client.get("/account/").status_code == 200
    page = client.get("/accounts/2fa/").content.decode()
    assert ">Security</a>" in page and "Authenticator App" in page


@pytest.mark.parametrize("make", [lambda: member("mod", roles.MODERATOR),
                                  lambda: member("boss", is_staff=True, is_superuser=True)])
def test_moderators_and_admins_must_set_up_two_factor_first(client, make):
    user = make()
    client.force_login(user)
    for path in ("/account/", "/moderation/", "/show/add"):
        response = client.get(path)
        assert response.status_code == 302 and response["Location"] == "/accounts/2fa/", path
    assert client.get("/accounts/2fa/").status_code == 200
    assert client.get("/accounts/2fa/totp/activate/").status_code in (200, 302)  # may ask for the password first

    app(user)
    assert client.get("/account/").status_code == 200


def test_recovery_codes_alone_dont_count(client):
    mod = member("mod", roles.MODERATOR)
    Authenticator.objects.create(user=mod, type=Authenticator.Type.RECOVERY_CODES, data={"seed": "x"})
    client.force_login(mod)
    assert client.get("/account/")["Location"] == "/accounts/2fa/"


def test_changing_two_factor_asks_for_the_password_not_an_emailed_code(client, settings):
    assert "code" not in settings.ACCOUNT_REAUTHENTICATION_METHODS


def test_account_pages_from_allauth_have_the_tabs_once(client):
    client.force_login(member("ann"))
    for path in ("/accounts/password/change/", "/accounts/email/", "/accounts/2fa/"):
        page = client.get(path).content.decode()
        assert page.count("<h1>Account</h1>") == 1 and page.count('class="tab-card"') == 1, path


def test_the_back_office_signs_in_through_the_sites_sign_in_page(client):
    response = client.get("/admin/login/?next=/admin/")
    assert response.status_code == 302 and response["Location"].startswith("/accounts/login/")


def test_the_back_office_is_only_at_its_home_network_address(client, settings):
    settings.BACK_OFFICE_HOST = "10.0.0.150"
    settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, "10.0.0.150", "staging.mnvibe.com"]
    assert client.get("/admin/", HTTP_HOST="staging.mnvibe.com").status_code == 404
    assert client.get("/admin/login/", HTTP_HOST="staging.mnvibe.com").status_code == 404
    assert client.get("/admin/", HTTP_HOST="10.0.0.150:8443").status_code == 302  # on to sign in


def test_the_account_menu_links_to_the_back_office_address(client, settings):
    settings.BACK_OFFICE_ORIGIN = "https://10.0.0.150:8443"
    boss = member("boss", is_staff=True, is_superuser=True)
    app(boss)
    client.force_login(boss)
    assert 'href="https://10.0.0.150:8443/admin/">Back office' in client.get("/account/").content.decode()


def test_anonymizing_removes_every_authenticator(settings):
    settings.ENVIRONMENT = "staging"
    app(member("ann"))
    app(member("boss", is_staff=True, is_superuser=True))
    call_command("anonymize_users", yes=True)
    assert not Authenticator.objects.exists()


def test_the_first_security_key_is_suggested_as_primary_not_master():
    from mnvibe.accounts.adapters import MFAAdapter

    ann = member("ann")
    kind = Authenticator.Type.WEBAUTHN
    assert MFAAdapter().generate_authenticator_name(ann, kind) == "Primary key"
    Authenticator.objects.create(user=ann, type=kind, data={"name": "Primary key"})
    assert MFAAdapter().generate_authenticator_name(ann, kind) == "Backup key"


def test_recovery_codes_are_shown_only_when_made(client):
    from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes

    ann = member("ann")
    app(ann)
    RecoveryCodes.activate(ann)
    client.force_login(ann)
    page = client.get("/accounts/2fa/").content.decode()
    assert "/accounts/2fa/recovery-codes/generate/" in page  # a new set, any time
    assert 'href="/accounts/2fa/recovery-codes/"' not in page  # no View
    assert "/accounts/2fa/recovery-codes/download/" not in page


def test_app_secrets_and_recovery_seeds_are_stored_encrypted():
    from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
    from allauth.mfa.totp.internal.auth import TOTP

    ann = member("ann")
    totp = TOTP.activate(ann, "JBSWY3DPEHPK3PXP")
    codes = RecoveryCodes.activate(ann)
    totp.instance.refresh_from_db()
    assert "JBSWY3DPEHPK3PXP" not in str(totp.instance.data) and totp.instance.data["secret"].startswith("gAAAAA")
    assert RecoveryCodes(Authenticator.objects.get(user=ann, type="recovery_codes")).get_unused_codes() ==         codes.get_unused_codes()
    assert TOTP(totp.instance).validate_code("000000") in (True, False)  # decrypts without error


def test_secrets_stored_before_encryption_are_encrypted_by_the_migration():
    from importlib import import_module

    from django.apps import apps

    old = Authenticator.objects.create(user=member("ann"), type="totp", data={"secret": "JBSWY3DPEHPK3PXP"})
    import_module("mnvibe.accounts.migrations.0011_encrypt_two_factor_secrets").encrypt_existing(apps, None)
    old.refresh_from_db()
    from mnvibe.accounts.adapters import MFAAdapter

    assert MFAAdapter().decrypt(old.data["secret"]) == "JBSWY3DPEHPK3PXP"


def test_the_passkey_list_opens(client):
    ann = member("ann")
    client.post("/accounts/login/", {"login": "ann", "password": PASSWORD})  # a fresh sign-in: no password prompt
    Authenticator.objects.create(user=ann, type=Authenticator.Type.WEBAUTHN, data={"name": "Primary key", "credential": {}})
    page = client.get("/accounts/2fa/webauthn/")
    assert page.status_code == 200 and "Primary key" in page.content.decode()
