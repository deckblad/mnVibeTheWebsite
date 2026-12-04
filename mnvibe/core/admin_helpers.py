"""Back-office (Django admin) helpers.

Content is added and edited through the site's own forms (mnvibe.editing),
the same ones members will use. The back office lists and searches content
and sends each row to that form, so there is only one way to edit an item.
"""

from django.contrib import admin
from django.shortcuts import redirect
from django.utils.html import format_html


class ContentAdmin(admin.ModelAdmin):
    """Find content here; edit it with the site's form."""

    list_display = ["title", "status", "updated_at", "edit_link"]
    list_filter = ["status"]
    search_fields = ["title", "slug"]
    ordering = ["-updated_at"]
    list_display_links = None

    def has_add_permission(self, request):
        return False

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, object_id)
        if obj is None:
            return super().change_view(request, object_id, form_url, extra_context)
        return redirect(f"/{obj.url_prefix}/{obj.slug}/edit")

    @admin.display(description="Edit")
    def edit_link(self, obj):
        return format_html('<a href="/{}/{}/edit">Edit</a> · <a href="{}">View</a>',
                           obj.url_prefix, obj.slug, obj.get_absolute_url())
