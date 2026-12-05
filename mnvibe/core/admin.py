from django.contrib import admin

from .admin_helpers import ContentAdmin
from .models import Genre, Tagline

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
