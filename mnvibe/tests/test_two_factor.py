"""Two-factor sign-in, required for Moderators and Admins, and the back
office's sign-in."""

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
    roles.give(user, roles.USER, roles.CONTRIBUTOR, *role_names)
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
        assert page.count("<h1>Account</h1>") == 1 and page.count('class="content-card"') == 1, path


def test_the_back_office_signs_in_through_the_sites_sign_in_page(client):
    response = client.get("/admin/login/?next=/admin/")
    assert response.status_code == 302 and response["Location"].startswith("/accounts/login/")


def test_the_back_office_is_on_the_public_address(client, settings):
    settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, "staging.mnvibe.com"]
    response = client.get("/admin/", HTTP_HOST="staging.mnvibe.com")
    assert response.status_code == 302 and "/login/" in response["Location"]  # on to sign in
    boss = member("boss", is_staff=True, is_superuser=True)
    app(boss)
    client.force_login(boss)
    assert 'href="/admin/">Back office' in client.get("/account/").content.decode()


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


def test_new_recovery_codes_page_has_a_done_button(client):
    import time

    from allauth.account.internal.flows.login import AUTHENTICATION_METHODS_SESSION_KEY
    from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes

    ann = member("ann")
    client.force_login(ann)
    session = client.session  # signed in just now: no password prompt
    session[AUTHENTICATION_METHODS_SESSION_KEY] = [{"method": "password", "at": time.time(), "reauthenticated": True}]
    session["account_authentication_methods_user"] = str(ann.pk)
    session.save()
    RecoveryCodes.activate(ann)
    response = client.get("/accounts/2fa/recovery-codes/")
    assert response.status_code == 200, (response.status_code, response.get("Location"))
    page = response.content.decode()
    assert "You are only shown these once." in page and 'id="recovery_codes"' in page
    assert '<form method="get" action="/accounts/2fa/" id="codes_done">' in page and ">Done</button>" in page
    assert "I have saved my recovery codes" not in page and "accounts/recovery_codes.js" in page
    assert "mfa/js/recovery_codes.js" not in page
    page = client.get("/accounts/2fa/recovery-codes/").content.decode()  # seen: hidden from now on
    assert "You are only shown these once." not in page and "codes_done" not in page


@pytest.mark.parametrize("skip", [False, True])
def test_dev_can_skip_two_factor_for_admins(client, settings, skip):
    """settings.SKIP_TWO_FACTOR (DEV_SKIP_TWO_FACTOR, dev only): an Admin signs in with just the password,
    with no code asked even though they have an app, and one without any second step isn't sent to set one up."""
    settings.SKIP_TWO_FACTOR = skip
    boss = member("boss", is_staff=True, is_superuser=True)
    app(boss)
    response = client.post("/accounts/login/", {"login": "boss", "password": PASSWORD})
    assert ("/2fa/authenticate" in response["Location"]) is not skip
    newbie = member("newbie", is_staff=True, is_superuser=True)
    client.force_login(newbie)
    assert (client.get("/account/").status_code == 200) is skip


def test_skipping_two_factor_needs_dev():
    """The .env switch only counts where DJANGO_ENV is dev."""
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "settings.py").read_text()
    assert 'SKIP_TWO_FACTOR = ENVIRONMENT == "dev" and env.bool("DEV_SKIP_TWO_FACTOR", default=False)' in source
