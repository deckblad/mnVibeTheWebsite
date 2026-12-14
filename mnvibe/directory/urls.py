from django.urls import path

from mnvibe.releases.models import Release

from . import views
from .models import Artist, Label, Promoter, Venue

PERFORMANCE, RELEASE = Release.Kind.PERFORMANCE, Release.Kind.RELEASE

urlpatterns = [
    path("artist/<str:slug>", views.artist_detail, name="artist"),
    path("artist/<str:slug>/performances", views.entry_releases, {"model": Artist, "kind": PERFORMANCE}, name="artist-performances"),
    path("artist/<str:slug>/releases", views.entry_releases, {"model": Artist, "kind": RELEASE}, name="artist-releases"),
    path("artist/<str:slug>/artist-shows", views.entry_shows, {"model": Artist}, name="artist-shows"),
    path("venue/<str:slug>", views.venue_detail, name="venue"),
    path("venue/<str:slug>/venue-shows", views.entry_shows, {"model": Venue}, name="venue-shows"),
    path("promoter/<str:slug>", views.promoter_detail, name="promoter"),
    path("promoter/<str:slug>/promoter-shows", views.entry_shows, {"model": Promoter}, name="promoter-shows"),
    path("label/<str:slug>", views.label_detail, name="label"),
    path("label/<str:slug>/performances", views.entry_releases, {"model": Label, "kind": PERFORMANCE}, name="label-performances"),
    path("label/<str:slug>/releases", views.entry_releases, {"model": Label, "kind": RELEASE}, name="label-releases"),
    path("label/<str:slug>/label-shows", views.entry_shows, {"model": Label}, name="label-shows"),
]

# A-Z indexes: /artists, /artists/b, /artists/%23 (legacy /venues/1, /artists/~ redirect)
for section in views.SECTIONS:
    urlpatterns += [
        path(section, views.az_index, {"section": section}, name=section),
        path(f"{section}/<str:letter>", views.az_index, {"section": section}, name=f"{section}-letter"),
    ]
