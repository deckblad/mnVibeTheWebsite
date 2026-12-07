from django.contrib import admin
from django.shortcuts import redirect

from .admin_helpers import ContentAdmin
from .models import Genre, SiteSettings, Tagline

admin.site.site_header = admin.site.site_title = "mnVibe back office"
admin.site.index_title = "Back office"
admin.site.site_url = "/account/"


@admin.register(Genre)
class GenreAdmin(ContentAdmin):
    list_display = ["name", "slug", "edit_link"]
    list_filter = []
    search_fields = ["name", "slug"]
    ordering = ["name"]


@admin.register(Tagline)
class TaglineAdmin(admin.ModelAdmin):
    list_display = ["text"]
    search_fields = ["text"]


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    """One row: the list opens it straight away; it can't be added twice or deleted."""

    fieldsets = [
        ("General", {"fields": ["site_description"]}),
        ("Email", {"fields": ["email_sender"]}),
        ("Home page", {"fields": ["home_shows", "home_performances", "home_releases", "home_articles"]}),
        ("Lists", {"fields": ["per_page", "az_per_page", "search_per_page", "feed_size"]}),
        ("Shows", {"fields": ["just_announced_per_page", "series_ahead"]}),
        ("Members", {"fields": ["invitations_max", "member_suggestions", "member_suggest_after", "rejected_days"]}),
        ("Moderation", {"fields": ["trusted_threshold", "summary_hour", "queue_rows"]}),
        ("Uploads", {"fields": ["image_max_mb", "audio_max_mb", "uploads_per_window", "upload_window_minutes",
                                 "image_max_megapixels"]}),
        ("Pictures", {"fields": ["thumbnail_small_width", "thumbnail_large_width", "thumbnail_quality"]}),
    ]

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        return redirect("admin:core_sitesettings_change", SiteSettings.load().pk)
