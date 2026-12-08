"""allauth hooks: what happens when someone signs up."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

from . import roles


class AccountAdapter(DefaultAccountAdapter):
    def get_password_change_redirect_url(self, request):
        """Changing or setting a password goes back to the Profile tab."""
        from django.urls import reverse

        return reverse("account_profile")

    def get_from_email(self):
        """Account emails come from the sender in Site settings."""
        from mnvibe.core.models import site_settings

        return site_settings().from_email

    def save_user(self, request, user, form, commit=True):
        """A new member: their display name, and the User role."""
        user = super().save_user(request, user, form, commit=False)
        user.display_name = form.cleaned_data.get("display_name", "").strip()
        if commit:
            user.save()
            roles.give(user, roles.USER)
        return user


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def save_user(self, request, sociallogin, form=None):
        """A new member who signed up with Google or Facebook keeps one email
        address: the one on the sign-up form (allauth would also keep the
        provider's, if different). Accounts have one address each."""
        user = super().save_user(request, sociallogin, form)
        EmailAddress.objects.filter(user=user, primary=False).delete()
        return user

    def populate_user(self, request, sociallogin, data):
        """The name Google or Facebook gives becomes the suggested display name."""
        user = super().populate_user(request, sociallogin, data)
        full = " ".join(p for p in (data.get("first_name"), data.get("last_name")) if p)
        user.display_name = (data.get("name") or full or "").strip()[:150]
        return user

    def get_signup_form_initial_data(self, sociallogin):
        initial = super().get_signup_form_initial_data(sociallogin)
        initial["display_name"] = sociallogin.user.display_name
        return initial
