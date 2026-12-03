from .models import Tagline


def site(request):
    """Values every page needs: the random footer tagline."""
    return {"tagline": Tagline.objects.order_by("?").values_list("text", flat=True).first()}
