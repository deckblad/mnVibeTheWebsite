"""Top-level URLs.

Public URL shapes are fixed by the legacy site; see docs/migration.md#url-map.
Section URL modules are added as each app gets views.
"""

from allauth.account.decorators import secure_admin_login
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from mnvibe.accounts import views as accounts_views
from mnvibe.cases import views as cases_views
from mnvibe.core.errors import tunnel

# The back office signs in through the site's own sign-in page, so its attempt
# limits and two-factor step apply there too.
admin.site.login = secure_admin_login(admin.site.login)

urlpatterns = [
    path("admin/", admin.site.urls),  # staff only: owner and moderators
    path("errors/", tunnel, name="errors"),  # browsers' error reports, passed on to GlitchTip
    path("accounts/", include("allauth.urls")),  # sign up, login, reset
    path("tinymce/", include("tinymce.urls")),
    path("account/", include("mnvibe.accounts.urls")),  # the signed-in member's Account pages
    path("feed", accounts_views.my_feed, name="my_feed"),  # My Feed: what the member follows
    path("feed/unsubscribe/<str:token>", accounts_views.my_feed_unsubscribe, name="my_feed_unsubscribe"),
    path("moderation/", include("mnvibe.moderation.urls")),  # the review queue and the members list
    # Help -> Cases: support cases (a member's own; for staff, the cases they work)
    path("help/cases", cases_views.my_cases, name="my_cases"),
    path("help/cases/new", cases_views.new_case, name="case_new"),
    path("help/cases/<int:pk>", cases_views.case, name="case"),
    path("help/cases/<int:pk>/messages", cases_views.case_messages, name="case_messages"),
    path("", include("mnvibe.editing.urls")),  # /show/add, /artist/<slug>/edit ... (before public URLs)
    path("", include("mnvibe.events.urls")),  # /show/, /shows...
    path("", include("mnvibe.releases.urls")),  # /media/, /performances, /releases
    path("", include("mnvibe.directory.urls")),  # /artist/, /venue/, /artists ...
    path("", include("mnvibe.articles.urls")),  # /article/, /articles
    path("", include("mnvibe.network.urls")),  # /network
    path("", include("mnvibe.core.urls")),  # /, /genre/, /search
]

# In dev, Django serves uploaded files itself (Caddy does it on servers),
# including partial requests so the audio player can jump around.
if settings.DEBUG:
    from mnvibe.core import dev_media

    urlpatterns += static(settings.MEDIA_URL, view=dev_media.serve, document_root=settings.MEDIA_ROOT)
