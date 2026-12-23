"""Articles ("Stuff"): /article/<slug> and /articles."""

from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from mnvibe.core.models import site_settings
from mnvibe.core.pagination import paginate

from .models import Article


def article_detail(request, slug):
    page = Article.objects.exclude(page="").filter(slug=slug).first()
    if page is not None:  # a site page (Help) is at its own address
        return redirect(page.page_url)
    article = get_object_or_404(Article.objects.visible_to(request.user).select_related("byline"), slug=slug)
    return render(request, "articles/article_detail.html", {"article": article})


def articles(request):
    page = paginate(request, Article.objects.published().select_related("byline").order_by("-published_at"), site_settings().per_page)
    return render(request, "articles/article_list.html", {"page": page})


def help_page(request):
    """Help: the Help article, its About tab (next to Submission Guidelines, and Cases for members:
    mnvibe.cases.views)."""
    article = Article.help()
    if article is None:
        raise Http404
    return render(request, "articles/help.html", {"article": article, "page_title": "Help", "help_tab": "about"})


def guidelines_page(request):
    """Help -> Submission Guidelines: its own article, linked at the top of every add form; the same text members
    accept when they apply to post."""
    article = Article.guidelines()
    if article is None:
        raise Http404
    return render(request, "articles/help.html", {"article": article, "page_title": "Help",
                                                  "tab_title": "Help: Submission Guidelines", "help_tab": "guidelines"})
