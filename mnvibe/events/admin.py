from django.contrib import admin

from mnvibe.core.admin_helpers import ContentAdmin

from .models import Event, EventSeries


@admin.register(Event)
class EventAdmin(ContentAdmin):
    list_display = ["title", "starts_at", "venue", "status", "edit_link"]
    list_filter = ["status", "cancelled"]
    ordering = ["-starts_at"]
    date_hierarchy = "starts_at"
    list_select_related = ["venue"]


@admin.register(EventSeries)
class EventSeriesAdmin(admin.ModelAdmin):
    """Read-only list: series are made and changed on the show form."""

    list_display = ["title", "describe", "until", "slug"]
    search_fields = ["title"]
    readonly_fields = ["title", "slug", "rrule", "first_start", "duration", "until", "created_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
