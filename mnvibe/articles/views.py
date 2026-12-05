"""Articles ("Stuff"): /article/<slug> and /articles."""

from django.shortcuts import get_object_or_404, render

from mnvibe.core.models import site_settings
from mnvibe.core.pagination import paginate

from .models import Article


def article_detail(request, slug):
    article = get_object_or_404(Article.objects.visible_to(request.user).select_related("byline"), slug=slug)
    return render(request, "articles/article_detail.html", {"article": article})


def articles(request):
    page = paginate(request, Article.objects.published().select_related("byline").order_by("-published_at"), site_settings().per_page)
    return render(request, "articles/article_list.html", {"page": page})
