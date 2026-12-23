"""Site-wide roles.

A member can hold several roles at once; each adds abilities:

* **User**: has an account, but can't post. May apply to be a Contributor.
* **Contributor**: may add and edit their own shows, media, artists, venues...
  (anything but articles). Their work waits for review.
* **Trusted**: publishes straight away, without review.
* **Writer**: may write articles, and publishes straight away.
* **Moderator**: may edit and un-publish anything with a non-admin on its
  team, and sees unpublished items.
* **Admin**: everything, including deleting. This is Django's superuser
  flag, not a group.

All but Admin are Django groups, given in the back office (Members -> a
member -> Groups). New members get User when they sign up, and Contributor
when a Moderator or Admin approves their application
(an Application case: :mod:`mnvibe.cases`). What each role may do is decided in :mod:`mnvibe.core.permissions`.
"""

from django.contrib.auth.models import Group

USER, CONTRIBUTOR, TRUSTED = "User", "Contributor", "Trusted"
WRITER, MODERATOR, ADMIN = "Writer", "Moderator", "Admin"
#: The roles that are groups, in the order they're listed.
GROUPS = (USER, CONTRIBUTOR, TRUSTED, WRITER, MODERATOR)
#: The roles a member may be emailed about gaining or losing (if they ask).
ANNOUNCED = (CONTRIBUTOR, TRUSTED, WRITER, MODERATOR)


def roles(user) -> frozenset[str]:
    """The user's role names, Admin included. Kept on the user object for
    the rest of the request."""
    if not (user and user.is_authenticated and user.is_active):
        return frozenset()
    cached = getattr(user, "_mnvibe_roles", None)
    if cached is None:
        cached = frozenset(user.groups.filter(name__in=GROUPS).values_list("name", flat=True))
        if user.is_superuser:
            cached |= {ADMIN}
        user._mnvibe_roles = cached
    return cached


def has_role(user, *names: str) -> bool:
    """Does ``user`` hold any of the roles ``names``?"""
    return not roles(user).isdisjoint(names)


def listed(user) -> list[str]:
    """The user's roles in display order, e.g. ["User", "Contributor"]."""
    held = roles(user)
    return [name for name in (*GROUPS, ADMIN) if name in held]


def give(user, *names: str, quiet: bool = False) -> None:
    """Add ``user`` to the role groups ``names``. ``quiet``: without the
    "Role change" email (:mod:`mnvibe.accounts.signals`)."""
    user._quiet_roles = quiet
    for name in names:
        user.groups.add(Group.objects.get_or_create(name=name)[0])
    del user._quiet_roles
    user.__dict__.pop("_mnvibe_roles", None)


def take(user, *names: str) -> None:
    """Remove ``user`` from the role groups ``names``."""
    user.groups.remove(*Group.objects.filter(name__in=names))
    user.__dict__.pop("_mnvibe_roles", None)
