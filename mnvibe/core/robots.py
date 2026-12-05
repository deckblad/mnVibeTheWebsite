"""/robots.txt and /favicon.ico."""

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect
from django.templatetags.static import static

from . import seo

#: Pages search engines shouldn't visit: member, moderation and editing
#: pages, uploads and search results.
PRIVATE = ["/admin/", "/account/", "/accounts/", "/moderation/", "/members/", "/upload/", "/tinymce/",
           "/search", "/*/add$", "/*/edit$", "/*/delete$", "/*/discard$", "/*/authors$"]


def robots_txt(request):
    if settings.ENVIRONMENT != "production":  # staging and dev stay out of search engines
        lines = ["User-agent: *", "Disallow: /"]
    else:
        lines = ["User-agent: *", *(f"Disallow: {path}" for path in PRIVATE), "",
                 f"Sitemap: {seo.absolute('/sitemap.xml')}"]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


def favicon(request):
    return redirect(static("img/favicon.ico"), permanent=True)
