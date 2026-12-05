from django.urls import path

from . import views

urlpatterns = [
    path("", views.my_page, name="my"),
    path("invites", views.my_page, {"tab": "my_invites"}, name="my_invites"),
    path("rejected", views.my_page, {"tab": "my_rejected"}, name="my_rejected"),
    path("settings", views.settings_page, name="account_settings"),
    path("settings/notifications", views.notifications, name="account_notifications"),
]
