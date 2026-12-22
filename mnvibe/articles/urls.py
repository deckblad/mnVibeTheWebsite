from django.urls import path

from . import views

urlpatterns = [
    path("article/<str:slug>", views.article_detail, name="article"),
    path("articles", views.articles, name="articles"),
    path("help", views.help_page, name="help"),
    path("guidelines", views.guidelines_page, name="guidelines"),
]
