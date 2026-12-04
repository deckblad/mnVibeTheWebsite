from django.contrib import admin

from .models import Upload


@admin.register(Upload)
class UploadAdmin(admin.ModelAdmin):
    """Read-only: who uploaded what, and when."""

    list_display = ["started_at", "user", "kind", "filename", "megabytes"]
    list_filter = ["kind"]
    search_fields = ["filename", "user__username"]
    date_hierarchy = "started_at"

    @admin.display(description="MB")
    def megabytes(self, obj):
        return round(obj.size / 1024 ** 2, 1)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
