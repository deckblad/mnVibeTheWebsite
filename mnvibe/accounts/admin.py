from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Membership, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ["username", "email", "display_name", "trust_level", "is_staff", "last_login"]
    list_filter = ["trust_level", "is_staff", "is_active"]
    search_fields = ["username", "email", "display_name"]
    fieldsets = [
        *BaseUserAdmin.fieldsets,
        ("mnVibe", {"fields": ["display_name", "trust_level", "approved_submissions"]}),
    ]


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "role", "state", "content_type", "object_id", "created_at"]
    list_filter = ["role", "state", "content_type"]
    search_fields = ["user__username"]
    raw_id_fields = ["user", "invited_by"]
