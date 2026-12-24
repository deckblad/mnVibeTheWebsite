from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from . import roles
from .models import Membership, Notifications, User


class NotificationsInline(admin.StackedInline):
    model = Notifications
    can_delete = False


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Roles: tick User, Contributor, Trusted, Writer or Moderator under Groups.
    Admin is "Superuser status"."""

    list_display = ["username", "email", "display_name", "role_list", "created", "last_login"]
    list_filter = ["groups", "is_superuser", "is_staff", "is_active"]
    search_fields = ["username", "email", "display_name"]
    fieldsets = [
        (None, {"fields": ["username", "password"]}),
        ("Personal info", {"fields": ["display_name", "first_name", "last_name", "email"]}),
        ("Roles", {
            "fields": ["groups", "is_superuser", "is_staff", "is_active"],
            "description": "Roles are the groups (User, Contributor, Trusted, Writer, Moderator). Superuser status "
                           "makes an Admin. Staff status opens this back office.",
        }),
        ("Important dates", {"fields": ["last_login", "date_joined"]}),
    ]
    inlines = [NotificationsInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("groups")

    @admin.display(description="Created date", ordering="date_joined")
    def created(self, user):
        return user.date_joined

    @admin.display(description="Roles")
    def role_list(self, user):
        names = [g.name for g in user.groups.all() if g.name in roles.GROUPS]
        return ", ".join([*names, *(["Admin"] if user.is_superuser else [])])


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "content_type", "object_id", "created_at"]
    list_filter = ["content_type"]
    search_fields = ["user__username"]
    raw_id_fields = ["user"]
