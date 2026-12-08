"""The back office (/admin/) is only served at its home-network address,
BACK_OFFICE_HOST:BACK_OFFICE_PORT. Caddy already refuses it on the public
address; this is the same rule in Django, in case Caddy's is ever changed."""

from urllib.parse import urlsplit

from django.conf import settings
from django.http import Http404
from django.urls import reverse


def url() -> str:
    """The back office's address, for the account menu."""
    return settings.BACK_OFFICE_ORIGIN + reverse("admin:index")


class OnlyAtItsAddress:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        admin = request.path == "/admin" or request.path.startswith("/admin/")
        if settings.BACK_OFFICE_HOST and admin and urlsplit(f"//{request.get_host()}").hostname != settings.BACK_OFFICE_HOST:
            raise Http404
        return self.get_response(request)
