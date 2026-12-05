"""The authors page: /artist/<slug>/authors (and so on for every kind).
The rules are in ``mnvibe.accounts.authors``. Owners un-publish on the
edit form (its status box)."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from mnvibe.accounts import authors
from mnvibe.accounts.models import Membership, Role, User
from mnvibe.core.permissions import publishes_directly, team

from .views import KINDS, _deny


def _item(kind, slug):
    return get_object_or_404(KINDS[kind].model, slug=slug)


def member_search(request):
    """Suggestions for the invite box, as JSON: only for members who may
    invite, after a couple of letters, a few names at a time."""
    from django.core.exceptions import PermissionDenied
    from django.http import JsonResponse

    from mnvibe.core.permissions import publishes_directly

    if not (request.user.is_authenticated and publishes_directly(request.user)):
        raise PermissionDenied
    return JsonResponse({"members": authors.suggest(request.GET.get("q", ""))})


def manage(request, kind, slug):
    """The authors page: everyone on the item, with their roles. Owners,
    Moderators and Admins invite, change and remove authors; any author may
    leave. Members who don't publish directly (Users) only see the list."""
    item = _item(kind, slug)
    user = request.user
    if not authors.sees_authors(user, item):
        return _deny(request)
    trusted = publishes_directly(user)
    managing = trusted and authors.can_manage(user, item)
    if request.method == "POST":
        if not trusted:
            return redirect(request.path)
        done = _change(request, item, managing)
        if done == "left":
            return redirect(item.get_absolute_url())
        return redirect(request.path)
    return render(request, "editing/authors.html", {
        "item": item, "authors": authors.authors(item), "managing": managing,
        "inviting": authors.can_invite(user, item),
        "roles": Role.choices, "on_team": trusted and user in team(item),
    })


def _change(request, item, managing):
    post, user = request.POST, request.user
    action = post.get("action")
    member = User.objects.filter(pk=post.get("member")).first() if post.get("member", "").isdigit() else None
    try:
        if action == "leave":
            authors.remove(item, user)
            messages.success(request, f"You're no longer an author of “{item}”.")
            return "left"
        if not managing:
            messages.error(request, "Only owners can change the authors.")
            return ""
        if action == "invite":
            invitation = authors.invite(user, item, post.get("who", ""), post.get("role", ""))
            messages.success(request, f"Invited {invitation.user}.")
        elif action == "role" and member:
            authors.set_role(item, member, post.get("role", ""))
            messages.success(request, f"{member} is now {dict(Role.choices).get(post.get('role'), '').lower()}.")
        elif action == "remove" and member:
            pending = authors._memberships(item).filter(user=member, state=Membership.State.PENDING).exists()
            authors.remove(item, member)
            messages.success(request, f"Withdrew the invitation to {member}." if pending else f"Removed {member}.")
    except authors.AuthorError as e:
        messages.error(request, str(e))
    return ""

