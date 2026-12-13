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


def test_the_reset_email_sent_page_has_its_text_in_a_card(client):
    page = client.get("/accounts/password/reset/done/").content.decode()
    assert '<div class="panel">' in page
    assert "If an account exists with that email address, you will get a reset email." in page


def test_a_reset_for_an_address_with_no_account_sends_nothing(client, mailoutbox):
    response = client.post("/accounts/password/reset/", {"email": "nobody@example.com"})
    assert response.status_code == 302 and response.url == "/accounts/password/reset/done/"
    assert mailoutbox == []


def test_a_reset_for_a_members_address_sends_the_reset_email(client, mailoutbox):
    member("purple tractor dances slowly")
    client.post("/accounts/password/reset/", {"email": "ann@example.com"})
    assert [m.to for m in mailoutbox] == [["ann@example.com"]]


@pytest.mark.parametrize("url", ["/accounts/password/reset/key/1-bad-token/", "/accounts/password/reset/key/done/",
                                 "/accounts/confirm-email/nonsense/", "/accounts/inactive/"])
def test_account_pages_with_only_text_have_it_in_a_card(client, url):
    assert '<div class="panel">' in client.get(url, follow=True).content.decode()


def test_the_reset_form_has_its_text_and_field_in_a_card(client):
    page = client.get("/accounts/password/reset/").content.decode()
    assert page.index("<fieldset>") < page.index("Forgotten your password?") < page.index("</fieldset>")


def test_the_confirm_password_page_has_its_text_and_field_in_a_card(client):
    client.force_login(member("purple tractor dances slowly"))
    page = client.get("/accounts/reauthenticate/").content.decode()
    assert page.index("<h2>Password</h2>") < page.index("<fieldset>")
    assert page.index("<fieldset>") < page.index("Enter your password:") < page.index("</fieldset>")


def test_the_other_ways_to_confirm_are_buttons_in_a_titled_card(client):
    from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret

    ann = member("purple tractor dances slowly")
    TOTP.activate(ann, generate_totp_secret())
    client.force_login(ann)
    page = client.get("/accounts/reauthenticate/").content.decode()
    card = page[page.index('<section class="block alternatives">'):]
    assert "<h2>Alternative options</h2>" in card
    assert '<a class="button" href="/accounts/2fa/reauthenticate/' in card


@pytest.mark.parametrize("url", ["/accounts/login/", "/accounts/password/reset/", "/accounts/password/reset/done/",
                                 "/accounts/password/reset/key/1-bad-token/", "/accounts/inactive/"])
def test_sign_in_pages_have_everything_under_the_heading_in_the_content_card(client, url):
    page = client.get(url).content.decode()
    assert page.index('<div class="content-card">') < page.index("</h1>") < page.index("</main>")


def test_password_rules_are_listed_one_a_line_at_sign_up_and_only_there(client):
    page = client.get("/accounts/signup/").content.decode()
    assert "<br>Your password:<br>Can’t be too similar to your other personal information.<br>Must contain at least 15" in page
    assert page.count("Your password") == 1
    # Changing a password: no list, just the reason when one is refused, and the old password stays.
    ann = User.objects.create_user("ann", "ann@example.com", "an old Passphrase 1")
    client.force_login(ann)
    assert "at least 15" not in client.get("/accounts/password/change/").content.decode()
    response = client.post("/accounts/password/change/", {"oldpassword": "an old Passphrase 1",
                                                          "password1": "short1x", "password2": "short1x"})
    assert "at least 15" in response.content.decode()
    ann.refresh_from_db()
    assert ann.check_password("an old Passphrase 1")


@pytest.mark.parametrize("url", ["/accounts/password/reset/", "/accounts/confirm-email/"])
def test_contact_us_links_go_to_the_contact_address_in_site_settings(client, url):
    from mnvibe.core.models import site_settings

    values = site_settings()
    values.contact_email = "help@example.com"
    values.save()
    assert '<a href="mailto:help@example.com">contact us</a>' in client.get(url).content.decode()


def test_the_footer_has_a_contact_link_to_the_contact_address(client):
    page = client.get("/").content.decode()
    footer = page[page.index("<footer>"):]
    assert footer.index('<a class="contact-link" href="mailto:info@mnvibe.com">Contact</a>') < footer.index("RSS")


def test_two_factor_sign_in_has_cancel_beside_sign_in_and_the_security_key_in_a_titled_card(client, settings):
    from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret

    settings.SKIP_TWO_FACTOR = False
    TOTP.activate(member("purple tractor dances slowly"), generate_totp_secret())
    page = client.post("/accounts/login/", {"login": "ann", "password": "purple tractor dances slowly"},
                       follow=True).content.decode()
    assert page.index("<h2>2FA</h2>") < page.index("Your account is protected")
    assert page.index("</fieldset>") < page.index('class="secondary">Cancel</button>') < page.index(
        "<h2>Alternative options</h2>") < page.index('id="mfa_webauthn_authenticate"')
