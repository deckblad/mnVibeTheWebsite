from django.contrib.sitemaps.views import sitemap
from django.urls import path

from . import feeds, problems, robots, views
from .sitemaps import SITEMAPS

urlpatterns = [
    path("", views.home, name="home"),
    path("genre/<str:slug>", views.genre_detail, name="genre"),
    path("genre/<str:slug>/performances", views.genre_detail, {"tab": "performances"}, name="genre-performances"),
    path("genre/<str:slug>/releases", views.genre_detail, {"tab": "releases"}, name="genre-releases"),
    path("report-a-problem", problems.report, name="report-problem"),
    path("search", views.search, name="search"),
    path("search/node", views.legacy_search),
    path("search/suggest", views.search_suggest, name="search-suggest"),
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="sitemap"),
    path("robots.txt", robots.robots_txt, name="robots"),
    path("favicon.ico", robots.favicon),
    path("rss.xml", feeds.SiteFeed(), name="feed"),
    path("articles/rss.xml", feeds.ArticlesFeed(), name="feed-articles"),
    path("shows/rss.xml", feeds.ShowsFeed(), name="feed-shows"),
    path("performances/rss.xml", feeds.PerformancesFeed(), name="feed-performances"),
    path("releases/rss.xml", feeds.ReleasesFeed(), name="feed-releases"),
    path("artist/<str:slug>/rss.xml", feeds.ArtistFeed(), name="feed-artist"),
    path("venue/<str:slug>/rss.xml", feeds.VenueFeed(), name="feed-venue"),
    path("promoter/<str:slug>/rss.xml", feeds.PromoterFeed(), name="feed-promoter"),
    path("label/<str:slug>/rss.xml", feeds.LabelFeed(), name="feed-label"),
    path("genre/<str:slug>/rss.xml", feeds.GenreFeed(), name="feed-genre"),
    path("feed/<str:key>/rss.xml", feeds.MemberFeed(), name="feed-member"),
]
