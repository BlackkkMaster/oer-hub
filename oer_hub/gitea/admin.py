from django.contrib import admin

from gitea.models import WebhookEvent


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = (
        "event_type",
        "repository",
        "delivery_id",
        "processed",
        "created_at",
    )
    list_filter = ("event_type", "processed")
    search_fields = ("repository", "delivery_id", "error_message")
    readonly_fields = ("payload", "created_at", "updated_at")
