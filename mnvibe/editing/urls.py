"""Editing URLs, next to the public ones: /artist/add, /artist/<slug>/edit...

Included before the public URLs so /show/add is never read as a show
called "add" ("add" is a reserved slug).
"""

from django.urls import path

from . import ownership, uploads, views

urlpatterns = [
    path("upload/chunk", uploads.upload_chunk, name="upload-chunk"),
    path("upload/discard", uploads.discard_upload, name="upload-discard"),
    path("members/search", ownership.member_search, name="member-search"),
]
for kind in views.KINDS:
    urlpatterns += [
        path(f"{kind}/add", views.edit, {"kind": kind}, name=f"{kind}-add"),
        path(f"{kind}/<str:slug>/edit", views.edit, {"kind": kind}, name=f"{kind}-edit"),
        path(f"{kind}/<str:slug>/delete", views.delete, {"kind": kind}, name=f"{kind}-delete"),
        path(f"{kind}/<str:slug>/discard", views.discard, {"kind": kind}, name=f"{kind}-discard"),
        path(f"{kind}/<str:slug>/authors", ownership.manage, {"kind": kind}, name=f"{kind}-authors"),
    ]
