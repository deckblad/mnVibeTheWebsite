from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("article/<str:slug>", views.article_detail, name="article"),
    path("articles", views.articles, name="articles"),
    path("help", views.help_page, name="help"),
    path("help/guidelines", views.guidelines_page, name="guidelines"),
    path("guidelines", RedirectView.as_view(pattern_name="guidelines", permanent=True)),  # its address at launch
]
