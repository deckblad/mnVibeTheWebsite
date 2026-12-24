"""Emails a member (unless they turned it off) when they gain or lose the
Contributor, Trusted, Writer or Moderator role, whether that's done on a case (an application
or a Trusted review) or in the back office. Changing a password lifts the breached-password
block (`passwords.ChangeRequired`)."""

from allauth.account.signals import password_changed, password_reset, password_set
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from . import passwords, roles

User = get_user_model()


@receiver(m2m_changed, sender=User.groups.through)
def role_changed(sender, instance, action, reverse, pk_set, **kwargs):
    if action not in ("post_add", "post_remove") or not pk_set:
        return
    from mnvibe.moderation import notify

    if reverse:  # a group's members changed
        if instance.name not in roles.ANNOUNCED:
            return
        names, members = [instance.name], User.objects.filter(pk__in=pk_set)
    else:  # a member's groups changed
        names = list(Group.objects.filter(pk__in=pk_set, name__in=roles.ANNOUNCED).values_list("name", flat=True))
        members = [instance]
    if not names:
        return
    names = [n for n in roles.GROUPS if n in names]
    for member in members:
        member.__dict__.pop("_mnvibe_roles", None)
        if getattr(member, "_quiet_roles", False):
            continue  # roles.give(quiet=True)
        if action == "post_add":
            notify.role_changed(member, given=names)
        else:
            notify.role_changed(member, taken=names)


@receiver(password_changed)
@receiver(password_set)
@receiver(password_reset)
def password_replaced(sender, request, user, **kwargs):
    request.session.pop(passwords.CHANGE_REQUIRED, None)
