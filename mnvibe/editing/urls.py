"""Editing URLs, next to the public ones: /artist/add, /artist/<slug>/edit...

Included before the public URLs so /show/add is never read as a show
called "add" ("add" is a reserved slug).
"""

from django.urls import path

from . import uploads, views

urlpatterns = [
    path("upload/chunk", uploads.upload_chunk, name="upload-chunk"),
    path("upload/discard", uploads.discard_upload, name="upload-discard"),
]
for kind in views.KINDS:
    urlpatterns += [
        path(f"{kind}/add", views.edit, {"kind": kind}, name=f"{kind}-add"),
        path(f"{kind}/<str:slug>/edit", views.edit, {"kind": kind}, name=f"{kind}-edit"),
        path(f"{kind}/<str:slug>/delete", views.delete, {"kind": kind}, name=f"{kind}-delete"),
        path(f"{kind}/<str:slug>/discard", views.discard, {"kind": kind}, name=f"{kind}-discard"),
        path(f"{kind}/<str:slug>/remove-picture/<str:field>", views.remove_picture, {"kind": kind},
             name=f"{kind}-remove-picture"),
    ]
