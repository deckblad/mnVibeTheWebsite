"""Top-level URLs.

Public URL shapes are fixed by the legacy site; see docs/migration.md#url-map.
Section URL modules are added as each app gets views.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),  # staff only: owner and moderators
    path("accounts/", include("allauth.urls")),  # sign up, login, reset
    # path("my/", include("mnvibe.accounts.urls")),        # member dashboard
    # path("", include("mnvibe.events.urls")),             # /show/, /event/, /shows...
    # path("", include("mnvibe.releases.urls")),           # /audio/, /mixes, /releases
    # path("", include("mnvibe.directory.urls")),          # /artist/, /venue/, ...
    # path("", include("mnvibe.articles.urls")),           # /article/, /articles
    # path("", include("mnvibe.core.urls")),               # /, /genre/, feeds, sitemap
]
