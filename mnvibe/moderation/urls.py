from django.urls import path

from . import members, views

app_name = "moderation"
urlpatterns = [
    path("", views.queue, name="queue"),
    path("members", members.members, name="members"),
    path("<int:pk>/", views.detail, name="detail"),
]
