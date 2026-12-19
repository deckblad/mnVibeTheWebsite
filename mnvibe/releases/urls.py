from django.urls import path

from . import views

urlpatterns = [
    path("media", views.media, name="media"),
    path("media/<str:slug>", views.release_detail, name="release"),
    path("performances", views.old_list, {"key": "performances"}),  # the old site's lists
    path("releases", views.old_list, {"key": "releases"}),
]
