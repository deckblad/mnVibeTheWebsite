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
    the top menu), and how many members are past the Trusted threshold (Members (N)),
    and how many applications to be a Contributor wait (Applications (N)).
    The top menu's Moderation (N) shows them all added together."""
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
        from mnvibe.moderation.applications import waiting
        from mnvibe.moderation.members import DEFAULT, listed
        from mnvibe.moderation.notify import waiting_for

        values["queue_count"] = len(waiting_for(request.user))
        values["members_count"] = listed(DEFAULT).count()
        values["applications_count"] = waiting().count()
        values["moderation_count"] = (values["queue_count"] + values["members_count"]
                                      + values["applications_count"])
    return values
