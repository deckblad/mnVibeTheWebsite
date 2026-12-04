from django.contrib import admin

from mnvibe.core.admin_helpers import ContentAdmin

from .models import Event


@admin.register(Event)
class EventAdmin(ContentAdmin):
    list_display = ["title", "starts_at", "venue", "status", "edit_link"]
    list_filter = ["status", "cancelled"]
    ordering = ["-starts_at"]
    date_hierarchy = "starts_at"
    list_select_related = ["venue"]
