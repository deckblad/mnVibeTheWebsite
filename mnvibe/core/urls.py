from django.contrib.sitemaps.views import sitemap
from django.urls import path

from . import feeds, robots, views
from .sitemaps import SITEMAPS

urlpatterns = [
    path("", views.home, name="home"),
    path("genre/<str:slug>", views.genre_detail, name="genre"),
    path("search", views.search, name="search"),
    path("search/node", views.legacy_search),
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="sitemap"),
    path("robots.txt", robots.robots_txt, name="robots"),
    path("favicon.ico", robots.favicon),
    path("rss.xml", feeds.SiteFeed(), name="feed"),
    path("articles/rss.xml", feeds.ArticlesFeed(), name="feed-articles"),
    path("shows/rss.xml", feeds.ShowsFeed(), name="feed-shows"),
    path("performances/rss.xml", feeds.PerformancesFeed(), name="feed-performances"),
    path("releases/rss.xml", feeds.ReleasesFeed(), name="feed-releases"),
]
