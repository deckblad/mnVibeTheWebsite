"""Submissions in the back office, read-only until the review queue
(/moderation/) is built."""

from django.contrib import admin
from django.utils.html import format_html

from .models import Change, Submission


class ChangeInline(admin.TabularInline):
    model = Change
    fields = ["action", "content_type", "object_id", "item_link", "applied_at"]
    readonly_fields = fields
    extra = 0
    can_delete = False

    @admin.display(description="Item")
    def item_link(self, change):
        item = change.item
        return format_html('<a href="{}">{}</a>', item.get_absolute_url(), item) if item else "(gone)"


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ["__str__", "submitter", "state", "auto_approved", "submitted_at"]
    list_filter = ["state", "auto_approved"]
    search_fields = ["submitter__username", "submitter__display_name"]
    readonly_fields = ["submitter", "state", "auto_approved", "submitted_at", "reviewed_at", "reviewed_by",
                       "note_to_moderator", "moderator_note", "created_at"]
    inlines = [ChangeInline]

    def has_add_permission(self, request):
        return False
