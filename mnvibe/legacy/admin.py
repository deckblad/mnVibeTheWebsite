from django.contrib import admin

from .models import LegacyPath


@admin.register(LegacyPath)
class LegacyPathAdmin(admin.ModelAdmin):
    list_display = ["path", "target", "note"]
    search_fields = ["path", "target"]
