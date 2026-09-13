from django.contrib import admin

from .models import NotificationChannel, NotificationDelivery


@admin.register(NotificationChannel)
class NotificationChannelAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "channel_type", "target", "is_active")
    list_filter = ("channel_type", "is_active")
    search_fields = ("name", "target")


@admin.register(NotificationDelivery)
class NotificationDeliveryAdmin(admin.ModelAdmin):
    list_display = ("id", "channel", "kind", "status", "created_at")
    list_filter = ("kind", "status")
    search_fields = ("kind", "response_text")
