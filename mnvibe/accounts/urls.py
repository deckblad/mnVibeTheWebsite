from django.urls import path

from . import views

urlpatterns = [
    path("", views.my_page, name="my"),
    path("settings", views.settings_page, name="account_settings"),
    path("settings/notifications", views.notifications, name="account_notifications"),
]
