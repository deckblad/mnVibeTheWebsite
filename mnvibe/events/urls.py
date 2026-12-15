from django.urls import path
from django.views.generic import RedirectView

from . import views

# Legacy paths, kept exactly (including the underscore in shows_upcoming). Upcoming and Past are weeks of /shows now.
all_shows = RedirectView.as_view(pattern_name="shows", permanent=True, query_string=True)

urlpatterns = [
    path("show/<str:slug>", views.show_detail, name="show"),
    path("show/<str:slug>/calendar.ics", views.show_calendar, name="show-calendar"),
    path("shows", views.shows, name="shows"),
    path("shows_upcoming", all_shows),
    path("shows-just-announced", views.shows_just_announced, name="shows-just-announced"),
    path("shows-past", all_shows),
]
