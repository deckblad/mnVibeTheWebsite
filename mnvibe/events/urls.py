from django.urls import path

from . import views

# Legacy paths, kept exactly (including the underscore in shows_upcoming).
urlpatterns = [
    path("show/<str:slug>", views.show_detail, name="show"),
    path("show/<str:slug>/calendar.ics", views.show_calendar, name="show-calendar"),
    path("shows", views.shows, name="shows"),
    path("shows_upcoming", views.shows_upcoming, name="shows-upcoming"),
    path("shows-just-announced", views.shows_just_announced, name="shows-just-announced"),
    path("shows-past", views.shows_past, name="shows-past"),
    path("shows-all", views.shows_all, name="shows-all"),
]
