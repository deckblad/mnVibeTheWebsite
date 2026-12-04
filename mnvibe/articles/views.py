"""Articles ("Stuff"): /article/<slug> and /articles."""

from django.shortcuts import get_object_or_404, render

from mnvibe.core.pagination import paginate

from .models import Article

PER_PAGE = 10


def article_detail(request, slug):
    article = get_object_or_404(Article.objects.visible_to(request.user).select_related("byline"), slug=slug)
    return render(request, "articles/article_detail.html", {"article": article})


def articles(request):
    page = paginate(request, Article.objects.published().select_related("byline").order_by("-published_at"), PER_PAGE)
    return render(request, "articles/article_list.html", {"page": page})
