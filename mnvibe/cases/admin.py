from django.contrib import admin

from .models import Case, Message


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    fields = ["created_at", "author", "from_staff", "event", "body"]
    readonly_fields = ["created_at"]


@admin.register(Case)
class CaseAdmin(admin.ModelAdmin):
    list_display = ["pk", "subject", "member", "kind", "state", "approval", "updated_at"]
    list_filter = ["kind", "state", "approval"]
    search_fields = ["subject", "member__username", "member__display_name"]
    raw_id_fields = ["member", "opened_by", "decided_by"]
    readonly_fields = ["created_at", "updated_at"]
    inlines = [MessageInline]
