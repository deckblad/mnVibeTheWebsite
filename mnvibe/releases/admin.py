from django.contrib import admin

from mnvibe.core.admin_helpers import ContentAdmin

from .models import Release


@admin.register(Release)
class ReleaseAdmin(ContentAdmin):
    list_display = ["title", "kind", "status", "updated_at", "edit_link"]
    list_filter = ["kind", "status"]
