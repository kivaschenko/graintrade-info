from django.db import models


class NotificationChannel(models.Model):
    CHANNEL_TYPES = (
        ("telegram", "Telegram"),
        ("webhook", "Webhook"),
    )

    name = models.CharField(max_length=80, unique=True)
    channel_type = models.CharField(max_length=20, choices=CHANNEL_TYPES)
    target = models.CharField(max_length=300)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.name


class NotificationDelivery(models.Model):
    channel = models.ForeignKey(NotificationChannel, on_delete=models.CASCADE)
    kind = models.CharField(max_length=50)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=20, default="queued")
    response_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
