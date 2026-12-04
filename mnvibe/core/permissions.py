"""Who may add, edit and delete content.

Every editing view, template link and preview asks these functions, so the
rules live in one place. Phase A: staff only. Phase B adds members: owners
and editors of an item may edit it (their changes moderated unless they
are trusted), and members may add new items, genres included. Members can
never delete anything; they ask an admin.
"""


def _staff(user) -> bool:
    return bool(user and user.is_authenticated and user.is_staff)


def can_add(user, model) -> bool:
    """May ``user`` create a new ``model`` item?"""
    return _staff(user)


def can_edit(user, item) -> bool:
    """May ``user`` edit ``item``?"""
    return _staff(user)


def can_delete(user, item) -> bool:
    """Only staff ever delete. Members ask an admin."""
    return _staff(user)


def sees_unpublished(user) -> bool:
    """May ``user`` view drafts and other unpublished items (as previews)?"""
    return _staff(user)
