import re

from django.conf import settings

from .models import Tagline
from .permissions import moderates


def short_version(version: str) -> str:
    """The release number from ``git describe``: "v0.12.0-5-gabc1234" -> "0.12.0". Anything else as it is."""
    m = re.match(r"v?(\d+\.\d+\.\d+)", version)
    return m.group(1) if m else version


def site(request):
    """Values every page needs: the random footer tagline, and for Moderators
    and Admins, how many submissions wait for them (Content (N) in
    the top menu, and the account menu's Moderation (N)). Cases (N) is how many of the cases they work have a member's
    message no staff member has opened since (mnvibe.cases). The menu button's badge adds it all up; for
    members it's their cases with an unread reply (Help's Cases (N))."""
    values = {"tagline": Tagline.objects.order_by("?").values_list("text", flat=True).first(),
              "moderates": moderates(request.user),
              "app_version": short_version(settings.APP_VERSION)}
    if settings.SENTRY_DSN:  # the browser's error tracking (base.html, js/errors.js)
        from .errors import role

        values["error_tracking"] = {"dsn": settings.SENTRY_DSN, "environment": settings.ENVIRONMENT,
                                    "release": settings.APP_VERSION, "role": role(request.user)}
    if settings.ENVIRONMENT == "production":  # dev and staging visits stay out of the numbers
        from .models import site_settings

        stats = site_settings()
        values["analytics_id"] = stats.google_analytics_id
        values["umami_id"] = stats.umami_website_id
    if values["moderates"]:
        from mnvibe.cases.views import staff_count
        from mnvibe.moderation.notify import waiting_for

        values["queue_count"] = len(waiting_for(request.user))
        values["moderation_count"] = values["queue_count"]
        values["cases_count"] = staff_count(request.user)
        values["menu_count"] = values["moderation_count"] + values["cases_count"]  # the account menu's badge
    elif request.user.is_authenticated:
        from mnvibe.cases.views import member_count

        values["cases_count"] = values["menu_count"] = member_count(request.user)
    return values
