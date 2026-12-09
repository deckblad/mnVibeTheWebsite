"""Strip personal data from member accounts on a copy of production.

Used by scripts/refresh-from-prod.sh. Staging is reachable from the
internet, so it must not hold members' real email addresses (and must
never email them) or working password hashes. Staff accounts keep their
email and password so the team can still log in.

Names are kept, so content reads the same as on production.

Every two-factor authenticator (app secrets, recovery codes, passkeys) is
removed, staff's included: staff set two-factor up again on staging. The
B2 backup keys are cleared, so staging never writes to production's bucket.

Refuses to run when DJANGO_ENV is "production".
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from mnvibe.accounts.models import User


class Command(BaseCommand):
    help = "Replace member emails and passwords with placeholders (never on production)."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation.")

    def handle(self, *args, yes, **options):
        if settings.ENVIRONMENT == "production":
            raise CommandError("Refusing to anonymize users when DJANGO_ENV=production.")
        if not yes and input(f"Anonymize members in the {settings.ENVIRONMENT} database? [y/N] ").lower() != "y":
            raise CommandError("Cancelled.")

        from allauth.account.models import EmailAddress
        from allauth.mfa.models import Authenticator

        members = User.objects.filter(is_staff=False)
        count = 0
        for user in members.iterator():
            placeholder = f"member{user.pk}@example.invalid"
            user.email = placeholder
            user.set_unusable_password()
            user.save(update_fields=["email", "password"])
            EmailAddress.objects.filter(user=user).update(email=placeholder)
            count += 1
        authenticators, _ = Authenticator.objects.all().delete()
        from mnvibe.core.models import SiteSettings

        SiteSettings.objects.update(backup_bucket="", backup_key_id="", backup_application_key="",
                                    backup_done_on=None, backup_status="")
        self.stdout.write(self.style.SUCCESS(
            f"Anonymized {count} member accounts; staff accounts unchanged. "
            f"Removed {authenticators} two-factor authenticators."))
