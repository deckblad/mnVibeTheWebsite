"""Password rules (NIST SP 800-63B) and the breached-password check at sign-in."""

import pytest
from allauth.account.models import EmailAddress
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from mnvibe.accounts import passwords
from mnvibe.accounts.models import User

pytestmark = pytest.mark.django_db


def refused(password, user=None):
    try:
        validate_password(password, user)
    except ValidationError as error:
        return [e.code for e in error.error_list]
    return []


def test_long_passphrases_of_any_characters_are_accepted():
    for password in ("purple tractor dances slowly", "ÉTÉ à la plage 🌊🌊🌊", "381926450172639485"):
        assert refused(password) == []


def test_short_long_and_breached_passwords_are_refused():
    assert "password_too_short" in refused("Tr0ub4dor&3xyz")  # 14
    assert "password_too_long" in refused("a" * 120 + "b c d e f")
    assert "password_too_common" in refused("1q2w3e4r5t6y7u8i")
    assert "password_too_common" in refused("PASSWORD1")  # any case


def test_the_sites_and_members_own_names_are_refused():
    ann = User(username="annexample", email="ann.e@example.com", display_name="Annabelle Example")
    assert "password_too_similar" in refused("mnvibe2024!!!!!!!!")
    assert "password_too_similar" in refused("annexample123456789", ann)
    assert "password_too_similar" in refused("Annabelle!!2024!!!!", ann)
    assert refused("mnvibe nights by the river", ann) == []


def test_breached_list_is_checked_at_any_length():
    assert passwords.is_breached("letmein")
    assert not passwords.is_breached("purple tractor dances slowly")


def member(password):
    ann = User.objects.create_user("ann", "ann@example.com", password)
    EmailAddress.objects.create(user=ann, email=ann.email, verified=True, primary=True)
    return ann


def test_signing_in_with_a_breached_password_requires_a_new_one(client):
    member("letmein")  # an old, imported password
    response = client.post("/accounts/login/", {"login": "ann", "password": "letmein"})
    assert response.status_code == 302
    page = client.get("/account/")
    assert page.status_code == 302 and page["Location"] == "/accounts/password/change/"
    assert client.get("/accounts/password/change/").status_code == 200

    client.post("/accounts/password/change/", {"oldpassword": "letmein", "password1": "purple tractor dances slowly",
                                               "password2": "purple tractor dances slowly"})
    assert client.get("/account/").status_code == 200


def test_signing_in_with_a_short_but_unbreached_password_is_left_alone(client):
    member("zq8!vkr2")
    client.post("/accounts/login/", {"login": "ann", "password": "zq8!vkr2"})
    assert client.get("/account/").status_code == 200
