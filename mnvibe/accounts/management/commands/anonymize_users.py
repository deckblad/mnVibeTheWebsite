"""Strip personal data from member accounts on a copy of production.

Used by scripts/restore-to-staging.sh. Staging is reachable from the
internet, so it must not hold members' real email addresses or working
password hashes. Staff accounts are left alone so the team can still log in.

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

        members = User.objects.filter(is_staff=False)
        count = 0
        for user in members.iterator():
            placeholder = f"member{user.pk}@example.invalid"
            user.email = placeholder
            user.set_unusable_password()
            user.save(update_fields=["email", "password"])
            EmailAddress.objects.filter(user=user).update(email=placeholder)
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Anonymized {count} member accounts; staff accounts unchanged."))
