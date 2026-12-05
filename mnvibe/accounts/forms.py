"""Sign-up (with a password, or with Google or Facebook) and account settings."""

from allauth.account.forms import SignupForm as AllauthSignupForm
from allauth.socialaccount.forms import SignupForm as AllauthSocialSignupForm
from django import forms

from . import turnstile
from .models import DISPLAY_NAME_HELP, Notifications, User

FIELD_ORDER = ["email", "username", "display_name", "password1", "password2", "turnstile"]


def display_name_field():
    return forms.CharField(
        label="Display name", max_length=User._meta.get_field("display_name").max_length,
        help_text=DISPLAY_NAME_HELP, widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )


class SignupForm(AllauthSignupForm):
    """allauth's form plus a display name and (when keys are set) the
    Turnstile check. The adapter saves the display name."""

    field_order = FIELD_ORDER

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["display_name"] = display_name_field()
        if turnstile.enabled():
            self.fields["turnstile"] = turnstile.TurnstileField()
        self.order_fields(FIELD_ORDER)


class SocialSignupForm(AllauthSocialSignupForm):
    """Finishing a Google or Facebook sign-up: choose a username; the display
    name starts as the name the provider gave."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["display_name"] = display_name_field()
        self.initial.setdefault("display_name", self.sociallogin.user.display_name)
        self.order_fields(FIELD_ORDER)


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["display_name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["display_name"].required = True


class NotificationsForm(forms.ModelForm):
    """Every notification is a choice here. The review-queue choice is only
    for Moderators and Admins. Published/Rejected aren't offered to members
    whose work publishes straight away (Trusted and up): nothing of theirs
    is reviewed, and what they chose before is kept."""

    class Meta:
        model = Notifications
        fields = ["published", "rejected", "invitations", "answers", "role_changes", "queue"]
        widgets = {"queue": forms.RadioSelect}

    def __init__(self, *args, moderator: bool, trusted: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.label_suffix = ""
        if not moderator:
            del self.fields["queue"]
        if trusted:
            del self.fields["published"], self.fields["rejected"]
