"""Submissions in the back office, read-only until the review queue
(/moderation/) is built."""

from django.contrib import admin
from django.utils.html import format_html

from .models import Change, ModerationSettings, Submission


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


@admin.register(ModerationSettings)
class ModerationSettingsAdmin(admin.ModelAdmin):
    """One row: the list opens it straight away, and it can't be added twice or deleted."""

    def has_add_permission(self, request):
        return not ModerationSettings.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        from django.shortcuts import redirect

        settings = ModerationSettings.load()
        return redirect("admin:moderation_moderationsettings_change", settings.pk)
