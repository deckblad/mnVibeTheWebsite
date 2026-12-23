from django.urls import path

from mnvibe.cases import views as cases

from . import views

urlpatterns = [
    path("", views.my_page, name="my"),
    path("rejected", views.my_page, {"tab": "my_rejected"}, name="my_rejected"),
    path("apply", cases.apply, name="account_apply"),
    path("profile", views.profile, name="account_profile"),
    path("profile/display-name", views.settings_page, name="account_display_name"),
    path("settings/notifications", views.notifications, name="account_notifications"),
    path("following", views.following_tab, name="account_following"),
    path("follow", views.follow, name="follow"),
]
