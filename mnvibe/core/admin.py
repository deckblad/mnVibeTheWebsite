from django import forms
from django.contrib import admin, messages
from django.shortcuts import redirect

from . import backups
from .admin_helpers import ContentAdmin
from .models import Genre, Problem, SiteSettings, Tagline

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


class SiteSettingsForm(forms.ModelForm):
    # Never shown again once saved; left empty, the saved key stays.
    application_key = forms.CharField(
        label="B2 application key", required=False, strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "off"}))
    clear_application_key = forms.BooleanField(label="Remove the B2 application key", required=False)

    class Meta:
        model = SiteSettings
        fields = "__all__"

    def save(self, commit=True):
        if self.cleaned_data.get("clear_application_key"):
            self.instance.backup_application_key = ""
        elif self.cleaned_data.get("application_key"):
            self.instance.backup_application_key = backups.encrypt(self.cleaned_data["application_key"])
        return super().save(commit)


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    """One row: the list opens it straight away; it can't be added twice or deleted."""

    form = SiteSettingsForm
    change_form_template = "admin/core/sitesettings/change_form.html"
    readonly_fields = ["application_key_saved", "nas_folder", "backup_done_on", "backup_status",
                       "media_backup_done_on", "media_backup_status"]

    fieldsets = [
        ("General", {"fields": ["site_description"]}),
        ("Analytics", {"fields": ["google_analytics_id", "umami_website_id"]}),
        ("Email", {"fields": ["email_sender", "contact_email", "my_feed_per_hour"]}),
        ("Home page", {"fields": ["home_shows", "home_performances", "home_releases"]}),
        ("Lists", {"fields": ["per_page", "az_per_page", "search_per_page", "feed_size"]}),
        ("Shows", {"fields": ["series_ahead"]}),
        ("Problems", {"fields": ["slow_page_ms"]}),
        ("Members", {"fields": ["rejected_days"]}),
        ("Moderation", {"fields": ["trusted_threshold", "summary_hour", "queue_rows", "hold_hours", "posts_per_hour"]}),
        ("Uploads", {"fields": ["image_max_mb", "audio_max_mb", "uploads_per_window", "upload_window_minutes",
                                 "image_max_megapixels"]}),
        ("Pictures", {"fields": ["thumbnail_small_width", "thumbnail_large_width", "thumbnail_quality"]}),
        ("Backups", {"fields": ["backup_bucket", "backup_key_id", "application_key_saved",
                                "application_key", "clear_application_key", "nas_folder",
                                "backup_done_on", "backup_status", "media_backup_done_on",
                                "media_backup_status"]}),
    ]

    @admin.display(description="NAS folder")
    def nas_folder(self, obj):
        from django.conf import settings

        return settings.ROLLING_BACKUP_HOST_DIR or "None"

    @admin.display(description="Saved B2 application key")
    def application_key_saved(self, obj):
        if not obj.backup_application_key:
            return "None"
        if backups.decrypt(obj.backup_application_key):
            return "Saved"
        return "Saved with a different SECRET_KEY: enter it again"

    def response_change(self, request, obj):
        if "_backup_now" in request.POST:
            try:
                messages.success(request, f"Database: {backups.run()}")
            except Exception as error:  # noqa: BLE001 - any failure is shown, and recorded by run()
                messages.error(request, f"Backup failed: {error}")
            if backups.media_wanted(SiteSettings.load()):
                backups.back_up_media.enqueue(force=True)
                messages.info(request, "Media: copying to B2 in the background.")
            return redirect(request.path)
        return super().response_change(request, obj)

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        return redirect("admin:core_sitesettings_change", SiteSettings.load().pk)


@admin.register(Problem)
class ProblemAdmin(admin.ModelAdmin):
    """What went wrong for visitors (mnvibe/core/problems.py): recorded by the site, only marked resolved here."""

    list_display = ["kind", "page", "short_detail", "count", "last_seen", "resolved"]
    list_display_links = ["page"]
    list_editable = ["resolved"]
    list_filter = ["kind", "resolved", "last_seen"]
    search_fields = ["page", "detail", "referrer"]
    ordering = ["resolved", "-last_seen"]
    list_per_page = 50
    fields = ["kind", "page", "detail", "last_url", "referrer", "member", "role", "count", "first_seen", "last_seen",
              "resolved"]
    readonly_fields = [f for f in fields if f != "resolved"]
    sortable_by = ["kind", "page", "count", "last_seen"]

    @admin.display(description="Detail")
    def short_detail(self, obj):
        return obj.detail if len(obj.detail) <= 120 else obj.detail[:119] + "…"

    def has_add_permission(self, request):
        return False
