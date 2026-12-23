from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Exists, OuterRef, Q
from django.db.models.functions import TruncDate
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django_tasks_db.models import DBTaskResult

from . import backups, health
from .admin_helpers import ContentAdmin
from .models import (
    BackgroundJob,
    Genre,
    IgnoredJob,
    JobRun,
    Problem,
    SentEmail,
    SiteHealth,
    SiteSettings,
    StorageSnapshot,
    Tagline,
)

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
        ("Site health", {"fields": ["media_growth_warning_gb", "b2_price_per_tb"]}),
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


class SuperuserOnly:
    """Site health pages: Admins only, and only to look at."""

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SiteHealth)
class SiteHealthAdmin(SuperuserOnly, admin.ModelAdmin):
    """One light per thing that can quietly stop (mnvibe/core/health.py)."""

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        values = SiteSettings.load()
        snapshot = StorageSnapshot.objects.order_by("-day").first()
        context = {
            **self.admin_site.each_context(request),
            "title": "Site health",
            "opts": self.model._meta,
            "checks": health.checks(),
            "snapshot": snapshot,
            "storage": _storage_rows(snapshot, values),
            "glitchtip_url": settings.GLITCHTIP_URL,
            "umami_url": settings.UMAMI_URL,
        }
        return TemplateResponse(request, "admin/core/sitehealth/health.html", context)


def _storage_rows(snapshot, values) -> list[tuple[str, str]]:
    if snapshot is None:
        return []
    grew = health.growth(snapshot)
    rows = [("Media", f"{health.size(snapshot.media_bytes)} in {snapshot.media_files:,} files")]
    if grew:
        change, days = grew
        plural = "s" * (days != 1)
        rows.append(("Media growth", f"{'+' if change >= 0 else ''}{health.size(change)} in {days} day{plural}"))
    rows.append(("Database", health.size(snapshot.database_bytes)))
    if snapshot.b2_bytes is not None:
        dollars = health.b2_dollars(snapshot.b2_bytes, values)
        rows.append(("B2 bucket", f"{health.size(snapshot.b2_bytes)}, about ${dollars:,.2f} a month"))
    return rows


@admin.register(StorageSnapshot)
class StorageSnapshotAdmin(SuperuserOnly, admin.ModelAdmin):
    """The daily storage measurements (mnvibe/core/health.py): sizes over time, and each day's biggest files."""

    list_display = ["day", "media_size", "media_change", "media_files", "database", "b2", "b2_cost"]
    list_display_links = ["day"]
    date_hierarchy = "day"
    list_per_page = 60
    fields = ["day", "taken_at", "media_size", "media_change", "media_files", "database", "b2", "b2_cost", "by_folder",
              "biggest_files", "warned"]
    readonly_fields = fields
    change_list_template = "admin/core/storagesnapshot/change_list.html"

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("-day")

    @admin.display(description="Media", ordering="media_bytes")
    def media_size(self, obj):
        return health.size(obj.media_bytes)

    @admin.display(description="Change")
    def media_change(self, obj):
        grew = health.growth(obj)
        if not grew:
            return "-"
        change, days = grew
        text = f"{'+' if change >= 0 else ''}{health.size(change)}" + (f" in {days} days" if days != 1 else "")
        if health.over_warning(grew, SiteSettings.load()):
            return format_html("<strong>{}</strong> (over the warning)", text)
        return text

    @admin.display(description="Database", ordering="database_bytes")
    def database(self, obj):
        return health.size(obj.database_bytes)

    @admin.display(description="B2", ordering="b2_bytes")
    def b2(self, obj):
        return health.size(obj.b2_bytes)

    @admin.display(description="B2 a month")
    def b2_cost(self, obj):
        dollars = health.b2_dollars(obj.b2_bytes, SiteSettings.load())
        return "-" if dollars is None else f"${dollars:,.2f}"

    @admin.display(description="By folder")
    def by_folder(self, obj):
        return _table(("Folder", "Size"), ((name, health.size(n)) for name, n in obj.folders))

    @admin.display(description="Biggest files")
    def biggest_files(self, obj):
        return _table(("File", "Size"), ((path, health.size(n)) for path, n in obj.largest))

    def changelist_view(self, request, extra_context=None):
        extra_context = {**(extra_context or {}), "disks": [
            {**row, "free_text": health.size(row["free"]), "total_text": health.size(row["total"])}
            for row in health.disks()]}
        return super().changelist_view(request, extra_context)


def _table(headings, rows):
    """A small read-only table for a back-office page."""
    head = format_html_join("", "<th scope=\"col\">{}</th>", ((h,) for h in headings))
    body = format_html_join("", "<tr><td>{}</td><td>{}</td></tr>", rows)
    return format_html("<table><thead><tr>{}</tr></thead><tbody>{}</tbody></table>", head, body)


@admin.register(SentEmail)
class SentEmailAdmin(SuperuserOnly, admin.ModelAdmin):
    """Every email the site sent or tried to send (mnvibe/core/mail.py), with who it went to; kept 90 days."""

    list_display = ["queued_at", "kind", "subject", "to", "state", "tries", "sent_at"]
    list_display_links = ["subject"]
    list_filter = ["kind", "state", "queued_at"]
    search_fields = ["subject", "recipients"]
    date_hierarchy = "queued_at"
    ordering = ["-queued_at"]
    list_per_page = 100
    fields = ["kind", "subject", "to", "queued_at", "state", "tries", "sent_at", "error"]
    readonly_fields = fields
    change_list_template = "admin/core/sentemail/change_list.html"

    @admin.display(description="Recipients")
    def to(self, obj):
        return ", ".join(obj.recipients)

    def changelist_view(self, request, extra_context=None):
        since = timezone.localdate() - timedelta(days=13)
        counts = (SentEmail.objects.filter(queued_at__date__gte=since)
                  .annotate(day=TruncDate("queued_at")).values("day", "kind")
                  .annotate(sent=Count("id", filter=Q(state=SentEmail.State.SENT)),
                            failed=Count("id", filter=Q(state=SentEmail.State.FAILED))))
        by_day = {}
        for row in counts:
            by_day.setdefault(row["day"], {})[row["kind"]] = row
        kinds = SentEmail.Kind.choices
        days = []
        for offset in range(14):
            day = timezone.localdate() - timedelta(days=offset)
            found = by_day.get(day, {})
            cells = [(found.get(kind, {}).get("sent", 0), found.get(kind, {}).get("failed", 0)) for kind, _ in kinds]
            days.append({"day": day, "cells": cells, "total": sum(sent for sent, _ in cells)})
        extra_context = {**(extra_context or {}), "email_days": days, "email_kinds": [label for _, label in kinds]}
        return super().changelist_view(request, extra_context)


@admin.register(JobRun)
class JobRunAdmin(SuperuserOnly, admin.ModelAdmin):
    """Each run of the scheduler's hourly jobs (run_scheduler), with what it printed; kept 30 days."""

    list_display = ["started_at", "job", "ok", "took", "short_output"]
    list_display_links = ["job"]
    list_filter = ["ok", "job", "started_at"]
    search_fields = ["output"]
    ordering = ["-started_at"]
    list_per_page = 100
    fields = ["job", "started_at", "finished_at", "took", "ok", "output"]
    readonly_fields = fields

    @admin.display(description="Took")
    def took(self, obj):
        return f"{(obj.finished_at - obj.started_at).total_seconds():.1f} s"

    @admin.display(description="Output")
    def short_output(self, obj):
        return obj.output if len(obj.output) <= 120 else obj.output[:119] + "…"


#: Task names for people.
TASK_NAMES = {
    "mnvibe.core.mail.deliver": "Send an email",
    "mnvibe.core.tasks.make_thumbnails": "Resize a picture",
    "mnvibe.core.tasks.make_waveform": "Draw a waveform",
    "mnvibe.core.tasks.heartbeat": "Heartbeat",
    "mnvibe.core.tasks.storage_snapshot": "Measure storage",
    "mnvibe.core.backups.back_up_media": "Back up media",
    "mnvibe.moderation.notify.send_email": "Write a notification",
    "mnvibe.accounts.digest.send_email": "Write a My Feed email",
    "mnvibe.moderation.holds.release": "Publish held content",
}


admin.site.unregister(DBTaskResult)


@admin.register(BackgroundJob)
class BackgroundJobAdmin(SuperuserOnly, admin.ModelAdmin):
    """The worker's jobs (django_tasks_db) and how each went; finished ones are kept 30 days."""

    list_display = ["enqueued_at", "job", "status", "took", "about"]
    list_display_links = ["job"]
    list_filter = ["status", "task_path", "enqueued_at"]
    ordering = ["-enqueued_at"]
    list_per_page = 100
    fields = ["job", "status", "enqueued_at", "run_after", "started_at", "finished_at", "took", "about", "error",
              "ignored_note"]
    readonly_fields = fields

    @admin.display(description="Ignored")
    def ignored_note(self, obj):
        row = IgnoredJob.objects.filter(job_id=obj.pk).first()
        return f"By {row.ignored_by} on {timezone.localtime(row.ignored_at):%Y/%m/%d %H:%M}" if row else "No"
    actions = ["ignore_jobs", "unignore_jobs"]

    def get_list_display(self, request):
        return [*self.list_display, "ignored"]

    @admin.display(description="Ignored", boolean=True, ordering="is_ignored")
    def ignored(self, obj):
        return obj.is_ignored

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            is_ignored=Exists(IgnoredJob.objects.filter(job_id=OuterRef("pk"))))

    @admin.action(description="Ignore")
    def ignore_jobs(self, request, queryset):
        count = health.ignore(queryset, str(request.user))
        messages.success(request, f"Ignored {count} job{'s' * (count != 1)}.")

    @admin.action(description="Stop ignoring")
    def unignore_jobs(self, request, queryset):
        count = health.unignore(queryset)
        messages.success(request, f"Stopped ignoring {count} job{'s' * (count != 1)}.")

    @admin.display(description="Job", ordering="task_path")
    def job(self, obj):
        return TASK_NAMES.get(obj.task_path, obj.task_path.rsplit(".", 1)[-1].replace("_", " ").capitalize())

    @admin.display(description="Took")
    def took(self, obj):
        if obj.started_at and obj.finished_at:
            return f"{(obj.finished_at - obj.started_at).total_seconds():.1f} s"
        return "-"

    @admin.display(description="About")
    def about(self, obj):
        """What the job was for: the file, or an email's recipients (never an email's contents)."""
        args = (obj.args_kwargs or {}).get("args") or []
        if obj.task_path == "mnvibe.core.mail.deliver":
            return ", ".join(args[2]) if len(args) > 2 else ""
        if obj.task_path.endswith(".send_email"):
            return args[0] if args else ""
        if obj.task_path.startswith("mnvibe.core.tasks.make_"):
            return args[0] if args else ""
        return ""

    @admin.display(description="Error")
    def error(self, obj):
        if not obj.traceback:
            return "-"
        return format_html("<pre>{}</pre>", obj.traceback)
