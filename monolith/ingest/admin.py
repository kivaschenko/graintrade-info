from django.contrib import admin

from .models import TelegramIngestLog


@admin.register(TelegramIngestLog)
class TelegramIngestLogAdmin(admin.ModelAdmin):
    list_display = ("id", "chat_id", "message_id", "created_offer_slug", "created_at")
    search_fields = ("chat_id", "message_id", "created_offer_slug")
