from django.contrib import admin

from mnvibe.core.admin_helpers import ContentAdmin

from .models import NetworkLink


@admin.register(NetworkLink)
class NetworkLinkAdmin(ContentAdmin):
    list_display = ["title", "url", "edit_link"]
    list_filter = []
    search_fields = ["title", "url"]
    ordering = ["title"]
