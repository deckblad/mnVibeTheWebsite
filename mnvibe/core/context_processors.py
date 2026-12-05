from .models import Tagline
from .permissions import moderates


def site(request):
    """Values every page needs: the random footer tagline, and for Moderators
    and Admins, how many submissions wait for them (Moderation Queue (N) in
    the top menu)."""
    values = {"tagline": Tagline.objects.order_by("?").values_list("text", flat=True).first(),
              "moderates": moderates(request.user)}
    if values["moderates"]:
        from mnvibe.moderation.notify import waiting_for

        values["queue_count"] = len(waiting_for(request.user))
    return values
