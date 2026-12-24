"""Who may add, edit, un-publish and delete content.

Every editing view, template link and preview asks these functions, so the
rules live in one place. The roles are described in
:mod:`mnvibe.accounts.roles`; in short:

* Members with only the User role can't post: they may apply to be a
  Contributor (an Application case: :mod:`mnvibe.cases`).
* Every item has one owner: whoever added it. Contributors add items and edit the items they own. New items wait as "Pending review", hidden
  until a moderator publishes them; changes to a published item are held
  for review while the public keeps seeing it as it was
  (:mod:`mnvibe.moderation.held`).
* Trusted members, Writers and Moderators publish straight away.
* Only Writers and Admins write articles; only Admins delete.
* Moderators edit and un-publish any item owned by a non-admin. Items
  owned by an Admin or nobody (most of the imported site) stay Admin-only.
* Owners may un-publish their items.
* Genres are shared by everyone: Contributors who publish directly may add one;
  Moderators and Admins edit them.
* The Network page's links are Admins' only.
"""

from django.contrib.contenttypes.models import ContentType

from mnvibe.accounts.roles import CONTRIBUTOR, MODERATOR, TRUSTED, USER, WRITER, has_role


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and user.is_superuser)


def moderates(user) -> bool:
    """Moderators and Admins: see unpublished items, set status, feature
    articles, change web addresses (editing.forms.STAFF_FIELDS)."""
    return is_admin(user) or has_role(user, MODERATOR)


def can_submit(user) -> bool:
    """May ``user`` add or edit anything at all?"""
    return posts(user) or has_role(user, WRITER)


def posts(user) -> bool:
    """May ``user`` add shows, media, artists... (anything but articles)?"""
    return moderates(user) or has_role(user, CONTRIBUTOR)


def can_apply(user) -> bool:
    """May ``user`` apply to be a Contributor? (A blocked member, who holds
    no role at all, may not.)"""
    return has_role(user, USER) and not can_submit(user)


def held_back(user) -> bool:
    """Are ``user``'s new shows and media items limited per hour (moderation.holds)? Contributors and Trusted
    members; not Writers, Moderators or Admins."""
    return (has_role(user, CONTRIBUTOR, TRUSTED) and not is_admin(user)
            and not has_role(user, WRITER, MODERATOR))


def waits(user) -> bool:
    """Do ``user``'s new items wait out the hold (moderation.holds) before going live? Trusted members only:
    a Contributor's wait for a moderator instead, and go live when approved."""
    return held_back(user) and has_role(user, TRUSTED)


def publishes_directly(user) -> bool:
    """Is ``user``'s work published without review?"""
    return is_admin(user) or has_role(user, TRUSTED, WRITER, MODERATOR)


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


def owner(item):
    """The item's owner, or None."""
    from mnvibe.accounts.models import Membership

    if getattr(item, "pk", None) is None or not hasattr(item, "memberships"):
        return None
    found = Membership.objects.filter(
        content_type=ContentType.objects.get_for_model(item), object_id=item.pk).select_related("user").first()
    return found.user if found else None


def owns(user, item) -> bool:
    return bool(user and user.is_authenticated) and owner(item) == user


def admin_only(item) -> bool:
    """Is the item owned by an Admin (or nobody)? Then Moderators can't touch it."""
    found = owner(item)
    return found is None or found.is_superuser


def _moderator_may(user, item) -> bool:
    return has_role(user, MODERATOR) and not admin_only(item)


def can_add(user, model) -> bool:
    """May ``user`` create a new ``model`` item?"""
    if is_admin(user):
        return True
    if not can_submit(user) or _is_network_link(model):
        return False
    if _is_article(model):
        return has_role(user, WRITER)
    if _is_genre(model):
        return posts(user) and publishes_directly(user)
    return posts(user)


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
    if not owns(user, item):
        return False
    # Only Writers (and Admins) write articles; everything else takes a Contributor.
    return has_role(user, WRITER) if _is_article(item) else posts(user)


def can_unpublish(user, item) -> bool:
    """May ``user`` take ``item`` down? Admins, Moderators (within their
    reach) and the item's owner."""
    if is_admin(user):
        return True
    if not can_submit(user):
        return False
    return _moderator_may(user, item) or owns(user, item)


def can_delete(user, item) -> bool:
    """Only Admins ever delete. Everyone else asks an Admin."""
    return is_admin(user)


def sees_unpublished(user) -> bool:
    """May ``user`` view every unpublished item (as previews)? Members also
    see their own; see ``PublishedQuerySet.visible_to``."""
    return moderates(user)
