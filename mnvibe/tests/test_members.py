"""Members: signing up, roles, what each role may do, account settings."""

import pytest
from allauth.socialaccount.models import SocialLogin
from django.test import RequestFactory

from mnvibe.accounts import roles, turnstile
from mnvibe.accounts.adapters import SocialAccountAdapter
from mnvibe.accounts.models import Membership, Notifications, User
from mnvibe.articles.models import Article
from mnvibe.core import permissions
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist
from mnvibe.moderation.models import Submission

from .helpers import artist_data, member, on_team

pytestmark = pytest.mark.django_db


# --- Signing up ----------------------------------------------------------
SIGNUP = {"email": "ann@example.com", "username": "ann", "display_name": "Ann Example",
          "password1": "a long Passphrase 42", "password2": "a long Passphrase 42"}


@pytest.fixture
def no_turnstile(settings):
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = ""


def test_sign_up_asks_for_a_display_name_and_gives_the_user_role(client, no_turnstile):
    page = client.get("/accounts/signup/").content.decode()
    assert "Display name" in page and "Your real name, shown when your name appears on the site." in page
    missing = client.post("/accounts/signup/", {**SIGNUP, "display_name": ""})
    assert missing.status_code == 200 and not User.objects.exists()
    client.post("/accounts/signup/", SIGNUP)
    ann = User.objects.get(username="ann")
    assert ann.display_name == "Ann Example" and str(ann) == "Ann Example"
    assert roles.listed(ann) == ["User"]


def test_sign_up_turnstile_check(client, settings, monkeypatch):
    settings.TURNSTILE_SITE_KEY, settings.TURNSTILE_SECRET_KEY = "site", "secret"
    assert 'data-sitekey="site"' in client.get("/accounts/signup/").content.decode()
    tokens = []
    monkeypatch.setattr(turnstile, "verify", lambda token, remote_ip=None: tokens.append(token) or token == "good")
    failed = client.post("/accounts/signup/", {**SIGNUP, turnstile.RESPONSE_FIELD: "bad"})
    assert "couldn&#x27;t confirm you&#x27;re a person" in failed.content.decode() and not User.objects.exists()
    client.post("/accounts/signup/", {**SIGNUP, turnstile.RESPONSE_FIELD: "good"})
    assert tokens == ["bad", "good"] and User.objects.filter(username="ann").exists()


def test_google_or_facebook_name_becomes_the_suggested_display_name():
    sociallogin = SocialLogin(user=User())
    request = RequestFactory().get("/")
    SocialAccountAdapter().populate_user(request, sociallogin, {"first_name": "Ann", "last_name": "Example",
                                                                "email": "ann@example.com"})
    assert sociallogin.user.display_name == "Ann Example"
    initial = SocialAccountAdapter().get_signup_form_initial_data(sociallogin)
    assert initial["display_name"] == "Ann Example" and initial["email"] == "ann@example.com"


# --- What each role may do -----------------------------------------------
def test_a_users_work_waits_for_review(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    response = client.post("/artist/add", artist_data())
    act = Artist.objects.get()
    assert response["Location"] == act.get_absolute_url()
    assert act.status == Status.PENDING and act.created_by == ann
    assert Membership.objects.get().user == ann
    submission = Submission.objects.get()
    assert (submission.submitter, submission.state, submission.auto_approved) == (ann, "pending", False)

    # Only Ann (and moderators) can see it; she can keep changing it.
    page = client.get(act.get_absolute_url())
    assert page.status_code == 200
    assert "<strong>Publication Status:</strong> Pending review" in page.content.decode()
    assert "Night Shift" in client.get("/account/").content.decode()
    client.post(f"/artist/{act.slug}/edit", artist_data("Night Shift Crew", slug=act.slug))
    act.refresh_from_db()
    assert act.title == "Night Shift Crew" and act.status == Status.PENDING
    assert Submission.objects.count() == 1  # the same submission
    client.logout()
    assert client.get(act.get_absolute_url()).status_code == 404

    # Once published, she can still edit it; her changes are held (test_moderation).
    act.status = Status.PUBLISHED
    act.save()
    client.force_login(ann)
    assert client.get(f"/artist/{act.slug}/edit").status_code == 200


def test_trusted_members_publish_straight_away(client):
    tia = member("tia", roles.USER, roles.TRUSTED)
    client.force_login(tia)
    client.post("/artist/add", artist_data())
    act = Artist.objects.get()
    assert act.status == Status.PUBLISHED
    assert Submission.objects.get().auto_approved
    client.post(f"/artist/{act.slug}/edit", artist_data("Night Shift Crew", slug=act.slug))
    act.refresh_from_db()
    assert act.title == "Night Shift Crew" and act.status == Status.PUBLISHED
    # No web address box for members; owners get only Published or Draft.
    form = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert 'name="slug"' not in form
    assert 'value="pending"' not in form.split('name="status"')[1].split("</select>")[0]


def test_only_the_owner_edits_and_only_admins_delete(client):
    owner, stranger = member("own", roles.USER, roles.TRUSTED), member("x", roles.USER)
    act = Artist.objects.create(title="Shared", status=Status.DRAFT)
    on_team(owner, act)
    assert permissions.can_edit(owner, act) and not permissions.can_edit(stranger, act)
    assert permissions.can_unpublish(owner, act) and not permissions.can_unpublish(stranger, act)
    assert permissions.owner(act) == owner
    assert not any(permissions.can_delete(u, act) for u in (owner, stranger))
    assert permissions.can_delete(member("root", is_superuser=True), act)


def test_restricted_members_can_sign_in_but_not_add():
    nobody = member("quiet")
    assert not permissions.can_add(nobody, Artist) and not permissions.can_submit(nobody)


def test_articles_are_for_contributors_and_admins(client):
    tia, cora = member("tia", roles.USER, roles.TRUSTED), member("cora", roles.USER, roles.CONTRIBUTOR)
    assert not permissions.can_add(tia, Article) and permissions.can_add(cora, Article)
    client.force_login(tia)
    assert client.get("/article/add").status_code == 403
    assert "/article/add" not in client.get("/account/").content.decode()
    client.force_login(cora)
    client.post("/article/add", {"title": "Scene Report", "summary": "", "body": "<p>Hi</p>", "image_alt": ""})
    article = Article.objects.get()
    assert (article.byline, article.status) == (cora, Status.PUBLISHED)


def test_moderators_reach_items_owned_by_a_non_admin():
    root, mod, ann = member("root", is_superuser=True), member("mod", roles.USER, roles.MODERATOR), member("ann", roles.USER)
    admins_own = Artist.objects.create(title="Imported", status=Status.PUBLISHED)
    on_team(root, admins_own)
    shared = Artist.objects.create(title="Shared", status=Status.PUBLISHED)
    on_team(ann, shared)
    nobodys = Artist.objects.create(title="No team", status=Status.PUBLISHED)
    assert not permissions.can_edit(mod, admins_own) and not permissions.can_unpublish(mod, admins_own)
    assert permissions.can_edit(mod, shared) and permissions.can_unpublish(mod, shared)
    assert not permissions.can_edit(mod, nobodys)
    assert not permissions.can_delete(mod, shared)
    assert permissions.sees_unpublished(mod) and not permissions.sees_unpublished(ann)


def test_genres(client):
    ann, tia = member("ann", roles.USER), member("tia", roles.USER, roles.TRUSTED)
    mod = member("mod", roles.USER, roles.MODERATOR)
    techno = Genre.objects.create(name="Techno")
    assert not permissions.can_add(ann, Genre) and permissions.can_add(tia, Genre)
    assert not permissions.can_edit(tia, techno) and permissions.can_edit(mod, techno)


# --- My page and settings ------------------------------------------------
def test_my_page_lists_my_items_but_not_roles(client):
    ann = member("ann", roles.USER)
    act = Artist.objects.create(title="Night Shift", status=Status.PENDING)
    on_team(ann, act)
    client.force_login(ann)
    page = client.get("/account/").content.decode()
    assert "roles" not in page.lower()
    assert '<table class="listing content-table">' in page and "<td>Artist</td>" in page
    assert ">Night Shift</a></th>" in page and "<td><strong>Pending review</strong></td>" in page
    assert f'<a href="/artist/{act.slug}/edit" aria-label="Edit Night Shift">Edit</a>' in page
    assert "open its page and choose Edit" not in page
    assert "A moderator reviews what you add" in client.get("/account/").content.decode()


def test_my_page_add_links_are_alphabetical(client, staff):
    import re

    page = client.get("/account/").content.decode()
    links = re.findall(r'<li><a href="/[a-z]+/add">([^<]+)</a></li>', page)
    assert len(links) > 2 and links == sorted(links)


def test_content_and_rejected_are_the_first_account_tabs(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    for url, label, legend in (("/account/", "Content", "Content"), ("/account/rejected", "My Rejected Content (0)", "My Rejected Content")):
        page = client.get(url).content.decode()
        assert page.index("<h1>Account</h1>") < page.index("Signed in as ann (ann).")
        menu = page.split('<nav class="tabs" aria-label="Account settings">')[1].split("</nav>")[0]
        assert f'<a href="{url}" aria-current="page">{label}</a>' in menu
        assert menu.index(">Content<") < menu.index(">My Rejected Content (0)<") < menu.index(">Notifications<") < menu.index(">Profile<")
        assert menu and page.index('aria-label="Account settings"') < page.index(f'<h2 class="visually-hidden">{legend}</h2>')
        assert "<fieldset>" not in page
    assert ">Moderation (" not in client.get("/account/").content.decode()  # members don't moderate


@pytest.mark.parametrize("role", [roles.TRUSTED, roles.CONTRIBUTOR, roles.MODERATOR])
def test_every_member_has_the_rejected_tab(client, role):
    client.force_login(member("pat", roles.USER, role))
    assert ">My Rejected Content (0)</a>" in client.get("/account/").content.decode()
    assert client.get("/account/rejected").status_code == 200


def test_display_name_can_be_changed(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    assert client.post("/account/profile/display-name", {"display_name": ""}).status_code == 200
    response = client.post("/account/profile/display-name", {"display_name": "Ann B. Example"})
    assert response["Location"] == "/account/profile"
    ann.refresh_from_db()
    assert ann.display_name == "Ann B. Example"


def test_profile_tab_shows_current_values_with_links(client):
    from allauth.account.models import EmailAddress

    ann = member("ann", roles.USER, display_name="Ann Example")
    EmailAddress.objects.create(user=ann, email=ann.email, verified=True, primary=True)
    client.force_login(ann)
    page = client.get("/account/profile").content.decode()
    assert '<a href="/account/profile" aria-current="page">Profile</a>' in page
    assert ">Display name<" not in page.split('aria-label="Account settings"')[1].split("</nav>")[0]  # no tab of its own
    assert "<td>Ann Example</td>" in page and f"<td>{ann.email}</td>" in page and "<td>Set</td>" in page
    for href in ("/account/profile/display-name", "/accounts/email/", "/accounts/password/change/"):
        assert f'<a href="{href}"' in page
    # A new address waiting for confirmation shows under the current one.
    EmailAddress.objects.create(user=ann, email="ann.new@example.com", verified=False, primary=False)
    assert "Changing to ann.new@example.com, waiting for confirmation" in client.get("/account/profile").content.decode()
    # No password (signed up with Google, say): Set instead of Change.
    ann.set_unusable_password()
    ann.save()
    client.force_login(ann)
    page = client.get("/account/profile").content.decode()
    assert "<td>Not set</td>" in page and '<a href="/accounts/password/set/"' in page


def test_password_change_goes_back_to_profile(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    response = client.post("/accounts/password/change/", {"oldpassword": "pw", "password1": "a-Long-new-pass-42",
                                                           "password2": "a-Long-new-pass-42"})
    assert response["Location"] == "/account/profile"


def test_notification_choices(client):
    ann = member("ann", roles.USER)
    # Every notification is opt-in.
    choices = ann.notifications
    assert not choices.published and not choices.rejected and choices.queue == Notifications.Queue.NONE
    client.force_login(ann)
    page = client.get("/account/settings/notifications").content.decode()
    assert '<h2 class="visually-hidden">Notifications</h2>' in page and "<legend>Submissions</legend>" in page and "Email me" not in page
    assert '<label for="id_published">Published</label>' in page and '<label for="id_rejected">Rejected</label>' in page
    assert "approved" not in page and "moderation queue" not in page
    assert '<p><button type="button" data-all-off hidden>All Off</button> <button type="submit">Save</button></p>' in page
    assert "accounts/notifications.js" in page
    client.post("/account/settings/notifications", {"rejected": "on"})
    saved = User.objects.get(pk=ann.pk).notifications
    assert saved.rejected and not saved.published
    client.post("/account/settings/notifications", {})  # unticked again
    assert not User.objects.get(pk=ann.pk).notifications.rejected

    mod = member("mod", roles.USER, roles.MODERATOR)
    client.force_login(mod)
    assert 'value="none" required id="id_queue_0" checked' in client.get("/account/settings/notifications").content.decode()
    client.post("/account/settings/notifications", {"published": "on", "queue": "each"})
    assert User.objects.get(pk=mod.pk).notifications.queue == Notifications.Queue.EACH


# --- Copies of production ------------------------------------------------
def test_anonymizing_keeps_names_and_removes_google_and_facebook(settings):
    from allauth.account.models import EmailAddress
    from allauth.socialaccount.models import SocialAccount, SocialApp, SocialToken
    from django.core.management import call_command

    settings.ENVIRONMENT = "staging"
    ann = member("ann", roles.USER)
    ann.display_name = "Ann Example"
    ann.save()
    EmailAddress.objects.create(user=ann, email=ann.email, verified=True, primary=True)
    boss = member("boss", is_staff=True, is_superuser=True)
    app = SocialApp.objects.create(provider="google", name="Google", client_id="id", secret="s")
    for user in (ann, boss):
        account = SocialAccount.objects.create(user=user, provider="google", uid=user.username,
                                               extra_data={"name": "Real Name"})
        SocialToken.objects.create(account=account, app=app, token="secret")
    call_command("anonymize_users", yes=True)
    ann.refresh_from_db()
    boss.refresh_from_db()
    assert ann.email.endswith("@example.invalid") and not ann.has_usable_password()
    assert EmailAddress.objects.get(user=ann).email == ann.email
    assert ann.display_name == "Ann Example"  # content reads as on production
    assert boss.email == "boss@example.com" and boss.has_usable_password()
    assert not SocialAccount.objects.exists() and not SocialToken.objects.exists()


def test_trusted_members_dont_get_submission_notification_choices(client):
    ann = member("ann", roles.USER, roles.TRUSTED)
    Notifications.objects.create(user=ann, published=True)
    client.force_login(ann)
    page = client.get("/account/settings/notifications").content.decode()
    assert "<legend>Submissions</legend>" not in page and "Role change" in page
    client.post("/account/settings/notifications", {"role_changes": "on"})
    choices = Notifications.objects.get(user=ann)
    assert choices.published and choices.role_changes  # the hidden choice is kept

    client.force_login(member("bob", roles.USER))
    assert "<legend>Submissions</legend>" in client.get("/account/settings/notifications").content.decode()


def test_publication_status_hidden_once_published(client):
    ann = member("ann", roles.USER, roles.TRUSTED)
    act = Artist.objects.create(title="Night Shift", status=Status.PUBLISHED, index_letter="N")
    on_team(ann, act)
    client.force_login(ann)
    page = client.get(act.get_absolute_url()).content.decode()
    assert "Publication Status" not in page and ">Edit</a>" in page


def test_publishing_a_members_item_approves_their_submission(client):
    ann, mod = member("ann", roles.USER), member("mod", roles.USER, roles.MODERATOR)
    client.force_login(ann)
    client.post("/artist/add", artist_data())
    act = Artist.objects.get()
    client.force_login(mod)
    client.post(f"/artist/{act.slug}/edit", {**artist_data(slug=act.slug), "status": Status.PUBLISHED})
    act.refresh_from_db()
    assert act.status == Status.PUBLISHED
    theirs = Submission.objects.get(submitter=ann)
    assert (theirs.state, theirs.reviewed_by, theirs.auto_approved) == ("approved", mod, False)


def test_one_email_address_per_account(client, settings):
    from allauth.account.models import EmailAddress

    ann = member("ann", roles.USER)
    EmailAddress.objects.create(user=ann, email=ann.email, verified=True, primary=True)
    client.force_login(ann)
    page = client.get("/accounts/email/").content.decode()
    assert "Make Primary" not in page and "Add Email" not in page
    assert ann.email in page and 'name="email"' in page  # one box: change it
    # The settings pages: "Account", the settings menu, then the page's own heading. Display name, email
    # address and password open from Profile, which stays the current tab.
    for url, tab, heading in (("/account/profile", "Profile", "Profile"),
                              ("/account/profile/display-name", "Profile", "Display name"),
                              ("/account/settings/notifications", "Notifications", "Notifications"),
                              ("/accounts/email/", "Profile", "Email address"),
                              ("/accounts/password/change/", "Profile", "Password")):
        html = client.get(url).content.decode()
        assert html.count("<h1>") == 1
        assert html.index("<h1>Account</h1>") < html.index('<nav class="tabs" aria-label="Account settings">')
        assert f'aria-current="page">{tab}</a>' in html, url
        assert html.index('<nav class="tabs" aria-label="Account settings">') < html.index(f'<h2 class="visually-hidden">{heading}</h2>')
    # Changing it: the new address waits for confirmation; then it replaces the old one.
    client.post("/accounts/email/", {"action_add": "", "email": "ann.new@example.com"})
    new = EmailAddress.objects.get(email="ann.new@example.com")
    assert not new.verified and EmailAddress.objects.filter(user=ann).count() == 2
    from allauth.account.models import EmailConfirmationHMAC

    client.post(f"/accounts/confirm-email/{EmailConfirmationHMAC(new).key}/")
    left = EmailAddress.objects.get(user=ann)
    assert (left.email, left.verified, left.primary) == ("ann.new@example.com", True, True)
