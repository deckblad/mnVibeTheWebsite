"""Who may add, edit, un-publish and delete content.

Every editing view, template link and preview asks these functions, so the
rules live in one place. The roles are described in
:mod:`mnvibe.accounts.roles`; in short:

* Members with the User role add items and edit the items they're on the
  team of (owner or editor). New items wait as "Pending review", hidden
  until a moderator publishes them; changes to a published item are held
  for review while the public keeps seeing it as it was
  (:mod:`mnvibe.moderation.held`).
* Trusted members, Contributors and Moderators publish straight away.
* Only Contributors and Admins write articles; only Admins delete.
* Moderators edit and un-publish any item that has a non-admin on its
  team. Items whose team is only Admins (most of the imported site) stay
  Admin-only.
* Owners may un-publish their items; editors may only edit.
* Genres are shared by everyone: members who publish directly may add one;
  Moderators and Admins edit them.
* The Network page's links are Admins' only.
"""

from django.contrib.contenttypes.models import ContentType

from mnvibe.accounts.roles import CONTRIBUTOR, MODERATOR, TRUSTED, USER, has_role


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and user.is_superuser)


def moderates(user) -> bool:
    """Moderators and Admins: see unpublished items, set status, feature
    articles. (Only Admins change web addresses: editing.forms.ADMIN_FIELDS.)"""
    return is_admin(user) or has_role(user, MODERATOR)


def can_submit(user) -> bool:
    """May ``user`` add or edit anything at all? (Every role but a
    restricted member's, who holds none.)"""
    return is_admin(user) or has_role(user, USER, TRUSTED, CONTRIBUTOR, MODERATOR)


def publishes_directly(user) -> bool:
    """Is ``user``'s work published without review?"""
    return is_admin(user) or has_role(user, TRUSTED, CONTRIBUTOR, MODERATOR)


def _is_article(model) -> bool:
    from mnvibe.articles.models import Article

    return model is Article or isinstance(model, Article)


def _is_genre(model) -> bool:
    from mnvibe.core.models import Genre

    return model is Genre or isinstance(model, Genre)


def _is_network_link(model) -> bool:
    """Network links and footer taglines: only Admins add and edit them."""
    from mnvibe.core.models import Tagline
    from mnvibe.network.models import NetworkLink

    return model in (NetworkLink, Tagline) or isinstance(model, (NetworkLink, Tagline))


def team(item) -> dict:
    """{user: role} for the item's active owners and editors."""
    from mnvibe.accounts.models import Membership

    if getattr(item, "pk", None) is None or not hasattr(item, "memberships"):
        return {}
    memberships = Membership.objects.filter(
        content_type=ContentType.objects.get_for_model(item), object_id=item.pk, state=Membership.State.ACTIVE,
    ).select_related("user")
    return {m.user: m.role for m in memberships}


def admin_only(item) -> bool:
    """Is the item's team only Admins (or nobody)? Then Moderators can't touch it."""
    return not any(not member.is_superuser for member in team(item))


def _moderator_may(user, item) -> bool:
    return has_role(user, MODERATOR) and not admin_only(item)


def can_add(user, model) -> bool:
    """May ``user`` create a new ``model`` item?"""
    if is_admin(user):
        return True
    if not can_submit(user) or _is_network_link(model):
        return False
    if _is_article(model):
        return has_role(user, CONTRIBUTOR)
    if _is_genre(model):
        return publishes_directly(user)
    return True


def can_edit(user, item) -> bool:
    """May ``user`` edit ``item``?"""
    if is_admin(user):
        return True
    if not can_submit(user) or _is_network_link(item):
        return False
    if _is_genre(item):
        return moderates(user)
    if _moderator_may(user, item):
        return True
    if user not in team(item):
        return False
    # Only Contributors (and Admins) write articles.
    return not (_is_article(item) and not has_role(user, CONTRIBUTOR))


def can_unpublish(user, item) -> bool:
    """May ``user`` take ``item`` down? Admins, Moderators (within their
    reach) and the item's owners. Editors may not."""
    from mnvibe.accounts.models import Role

    if is_admin(user):
        return True
    if not can_submit(user):
        return False
    return _moderator_may(user, item) or team(item).get(user) == Role.OWNER


def can_delete(user, item) -> bool:
    """Only Admins ever delete. Everyone else asks an Admin."""
    return is_admin(user)


def sees_unpublished(user) -> bool:
    """May ``user`` view every unpublished item (as previews)? Members also
    see their own; see ``PublishedQuerySet.visible_to``."""
    return moderates(user)
