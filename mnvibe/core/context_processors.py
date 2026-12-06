from django.conf import settings

from .models import Tagline
from .permissions import moderates


def site(request):
    """Values every page needs: the random footer tagline, and for Moderators
    and Admins, how many submissions wait for them (Content (N) in
    the top menu), and how many members are past the Trusted threshold (Members (N)).
    The top menu's Moderation (N) shows both added together."""
    values = {"tagline": Tagline.objects.order_by("?").values_list("text", flat=True).first(),
              "moderates": moderates(request.user),
              "app_version": settings.APP_VERSION.removeprefix("v")}
    if values["moderates"]:
        from mnvibe.moderation.members import DEFAULT, listed
        from mnvibe.moderation.notify import waiting_for

        values["queue_count"] = len(waiting_for(request.user))
        values["members_count"] = listed(DEFAULT).count()
        values["moderation_count"] = values["queue_count"] + values["members_count"]
    return values
