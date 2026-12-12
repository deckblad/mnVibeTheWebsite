"""allauth hooks: what happens when someone signs up, and two-factor names."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.models import Authenticator
from django.utils import timezone

from . import roles


class AccountAdapter(DefaultAccountAdapter):
    def get_password_change_redirect_url(self, request):
        """Changing or setting a password goes back to the Profile tab."""
        from django.urls import reverse

        return reverse("account_profile")

    def get_login_stages(self):
        """Dev with DEV_SKIP_TWO_FACTOR (settings.SKIP_TWO_FACTOR): no code or passkey step at sign-in."""
        from django.conf import settings

        stages = super().get_login_stages()
        if settings.SKIP_TWO_FACTOR:
            stages = [s for s in stages if s != "allauth.mfa.stages.AuthenticateStage"]
        return stages

    def get_from_email(self):
        """Account emails come from the sender in Site settings."""
        from mnvibe.core.models import site_settings

        return site_settings().from_email

    def save_user(self, request, user, form, commit=True):
        """A new member: their display name, and the User role."""
        user = super().save_user(request, user, form, commit=False)
        user.display_name = form.cleaned_data.get("display_name", "").strip()
        if form.cleaned_data.get("guidelines"):
            user.guidelines_accepted_at = timezone.now()
        if commit:
            user.save()
            roles.give(user, roles.USER)
        return user


class MFAAdapter(DefaultMFAAdapter):
    def encrypt(self, text):
        from .two_factor import fernet

        return fernet().encrypt(text.encode()).decode()

    def decrypt(self, encrypted_text):
        from .two_factor import fernet

        return fernet().decrypt(encrypted_text.encode()).decode()

    def generate_authenticator_name(self, user, type):
        """The name suggested for a member's first security key: "Primary
        key" (allauth says "Master key"). Later ones keep allauth's names."""
        if not Authenticator.objects.filter(user_id=user.pk, type=type).exists():
            return "Primary key"
        return super().generate_authenticator_name(user, type)
