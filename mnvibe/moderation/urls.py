from django.urls import path

from . import applications, members, views

app_name = "moderation"
urlpatterns = [
    path("", views.queue, name="queue"),
    path("members", members.members, name="members"),
    path("applications", applications.applications, name="applications"),
    path("<int:pk>/", views.detail, name="detail"),
]
