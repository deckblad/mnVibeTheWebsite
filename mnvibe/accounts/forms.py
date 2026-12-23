"""Sign-in, sign-up and account settings."""

from allauth.account import forms as allauth_forms
from allauth.account.forms import SignupForm as AllauthSignupForm
from django import forms
from django.contrib.auth import password_validation
from django.utils.html import format_html, format_html_join

from . import passwords, turnstile
from .models import DISPLAY_NAME_HELP, Application, Notifications, User

FIELD_ORDER = ["email", "username", "display_name", "password1", "password2", "turnstile"]


def display_name_field():
    return forms.CharField(
        label="Display name", max_length=User._meta.get_field("display_name").max_length,
        help_text=DISPLAY_NAME_HELP, widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )


class NoPasswordRules:
    """No list of password rules under the password box; a password that
    breaks one is refused with a message saying which."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "password1" in self.fields:
            self.fields["password1"].help_text = ""


class LoginForm(allauth_forms.LoginForm):
    """Signing in with a password that's on the breached list works, but the
    member must choose a new one before going on (`passwords.ChangeRequired`)."""

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        if password and not self.errors and passwords.is_breached(password):
            self.request.session[passwords.CHANGE_REQUIRED] = True
        return cleaned


class ChangePasswordForm(NoPasswordRules, allauth_forms.ChangePasswordForm):
    pass


class SetPasswordForm(NoPasswordRules, allauth_forms.SetPasswordForm):
    pass


class ResetPasswordKeyForm(NoPasswordRules, allauth_forms.ResetPasswordKeyForm):
    pass


def password_rules():
    """The password rules on their own lines under the field: "Your password:" and one rule a line ("Can't be ...", "Must contain ..."), taking
    "Your password" off each validator's sentence. Line breaks, not a list: the field is drawn in a paragraph."""
    rules = []
    for text in password_validation.password_validators_help_texts():
        rule = text.removeprefix("Your password ").strip()
        rules.append((rule[:1].upper() + rule[1:],))
    return format_html("<br>Your password:{}", format_html_join("", "<br>{}", rules))


class SignupForm(AllauthSignupForm):
    """allauth's form plus a display name and (when keys are set) the
    Turnstile check. The adapter saves the display name."""

    field_order = FIELD_ORDER
    template_name_p = "accounts/signup_fields.html"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["display_name"] = display_name_field()
        if "password1" in self.fields:
            self.fields["password1"].help_text = password_rules()
        if turnstile.enabled():
            self.fields["turnstile"] = turnstile.TurnstileField()
        self.order_fields(FIELD_ORDER)


class ApplicationForm(forms.ModelForm):
    """Applying to be a Contributor. The submission guidelines (the Help
    article) are read in the form, and accepted to apply."""

    class Meta:
        model = Application
        fields = ["wants_to_post"]
        widgets = {"wants_to_post": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, **kwargs):
        from mnvibe.articles.models import Article

        super().__init__(*args, **kwargs)
        self.label_suffix = ""
        self.guidelines_article = Article.guidelines()
        if self.guidelines_article is not None:
            self.fields["guidelines"] = forms.BooleanField(
                label="I've read and accept the submission guidelines",
                error_messages={"required": "Read and accept the submission guidelines."})


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["display_name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["display_name"].required = True


class NotificationsForm(forms.ModelForm):
    """Every notification is a choice here. The review-queue choice is only for Moderators and Admins; failed
    backups, media growth and stuck jobs only for Admins. Published/Rejected aren't offered to members whose work
    publishes straight away (Trusted and up): nothing of theirs is reviewed, and what they chose before is kept."""

    class Meta:
        model = Notifications
        fields = ["my_feed", "published", "rejected", "role_changes", "queue", "backup_failures", "media_growth",
                  "stuck_jobs"]
        widgets = {"queue": forms.RadioSelect, "my_feed": forms.RadioSelect}

    def __init__(self, *args, moderator: bool, trusted: bool = False, admin: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.label_suffix = ""
        if not moderator:
            del self.fields["queue"]
        if not admin:
            del self.fields["backup_failures"], self.fields["media_growth"], self.fields["stuck_jobs"]
        if trusted:
            del self.fields["published"], self.fields["rejected"]
