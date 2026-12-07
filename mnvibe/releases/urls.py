from django.urls import path

from . import views

urlpatterns = [
    path("media/<str:slug>", views.release_detail, name="release"),
    path("mixes", views.mixes, name="mixes"),
    path("releases", views.releases, name="releases"),
]
