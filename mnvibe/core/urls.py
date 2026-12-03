from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("genre/<str:slug>", views.genre_detail, name="genre"),
    path("search", views.search, name="search"),
    path("search/node", views.legacy_search),
]
