from django.urls import path

from . import views

urlpatterns = [
    path("media/<str:slug>", views.release_detail, name="release"),
    path("performances", views.performances, name="performances"),
    path("releases", views.releases, name="releases"),
]
