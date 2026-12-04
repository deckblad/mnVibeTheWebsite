"""Editing URLs, next to the public ones: /artist/add, /artist/<slug>/edit...

Included before the public URLs so /show/add is never read as a show
called "add" ("add" is a reserved slug).
"""

from django.urls import path

from . import views

urlpatterns = []
for kind in views.KINDS:
    urlpatterns += [
        path(f"{kind}/add", views.edit, {"kind": kind}, name=f"{kind}-add"),
        path(f"{kind}/<str:slug>/edit", views.edit, {"kind": kind}, name=f"{kind}-edit"),
        path(f"{kind}/<str:slug>/delete", views.delete, {"kind": kind}, name=f"{kind}-delete"),
    ]
