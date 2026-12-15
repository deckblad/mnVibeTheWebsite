"""/moderation/members (Moderators and Admins): members to consider for the
Trusted role, with how many of their submissions were published, rejected
or are waiting. Tick members, then Make Trusted or Remove Trust.

Listed: active Contributors (plain Users can't post, so have nothing to trust)
who aren't Admins, Writers or Moderators (those already publish
straight away). "Past Threshold" (the default) lists members who aren't
Trusted and have at least the Past Threshold of published submissions
(back office: Site settings); "Not Trusted" lists those who have
submitted anything; "Trusted" lists every Trusted member.
"""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import redirect, render
from django.urls import reverse

from mnvibe.accounts import roles
from mnvibe.core.models import site_settings

from .models import Submission
from .views import _check, _ids

#: The Role filter. Past Threshold is the default.
DEFAULT = "past"
FILTERS = {DEFAULT: "Past Threshold", "not": "Not Trusted", "trusted": "Trusted", "all": "All"}
#: The buttons: value -> (label, past tense).
ACTIONS = {"trust": ("Make Trusted", "Made Trusted"), "untrust": ("Remove Trust", "Removed Trust")}


def eligible():
    """Members whose Trusted role this page may change."""
    return (get_user_model().objects.filter(is_active=True, is_superuser=False, groups__name=roles.CONTRIBUTOR)
            .exclude(groups__name__in=[roles.WRITER, roles.MODERATOR]))


def listed(show):
    def count(state):
        return Count("submissions", filter=Q(submissions__state=state), distinct=True)

    found = eligible().annotate(
        published=count(Submission.State.APPROVED), rejected=count(Submission.State.REJECTED),
        pending=count(Submission.State.PENDING),
        trusted=Exists(get_user_model().groups.through.objects.filter(
            user=OuterRef("pk"), group__name=roles.TRUSTED)),
    )
    sent = Q(published__gt=0) | Q(rejected__gt=0) | Q(pending__gt=0)
    if show == DEFAULT:
        found = found.filter(trusted=False, published__gte=max(1, site_settings().trusted_threshold))
    elif show == "not":
        found = found.filter(sent, trusted=False)
    elif show == "trusted":
        found = found.filter(trusted=True)
    else:
        found = found.filter(sent | Q(trusted=True))
    return found.order_by("-published", "rejected", "display_name", "username")


def members(request):
    denied = _check(request)
    if denied:
        return denied
    show = request.GET.get("role", DEFAULT)
    if show not in FILTERS:
        show = DEFAULT
    if request.method == "POST":
        _change(request)
        url = reverse("moderation:members")
        return redirect(url if show == DEFAULT else f"{url}?role={show}")
    return render(request, "moderation/members.html", {
        "show": show, "show_label": FILTERS[show], "filters": FILTERS, "members": listed(show),
        "actions": {key: label for key, (label, _) in ACTIONS.items()},
    })


def _change(request):
    action = request.POST.get("action", "")
    if action not in ACTIONS:
        messages.error(request, "Choose Make Trusted or Remove Trust.")
        return
    chosen = list(eligible().filter(pk__in=list(_ids(request.POST.getlist("selected")))).order_by("username"))
    if not chosen:
        messages.error(request, "Tick at least one member first.")
        return
    trusting = action == "trust"
    changed = [m for m in chosen if roles.has_role(m, roles.TRUSTED) != trusting]
    for member in changed:
        (roles.give if trusting else roles.take)(member, roles.TRUSTED)
    if changed:
        names = ", ".join(str(m) for m in changed)
        messages.success(request, f"{ACTIONS[action][1]}: {names}.")
    unchanged = [str(m) for m in chosen if m not in changed]
    if unchanged:
        state = "already Trusted" if trusting else "not Trusted"
        messages.error(request, f"Not done. {', '.join(unchanged)}: {state}.")
