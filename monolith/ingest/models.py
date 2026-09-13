from django.db import models


class TelegramIngestLog(models.Model):
    chat_id = models.CharField(max_length=64)
    message_id = models.CharField(max_length=64)
    raw_payload = models.JSONField(default=dict)
    created_offer_slug = models.CharField(max_length=190)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["chat_id", "message_id"], name="uniq_ingest_telegram_message"
            )
        ]
        ordering = ["-created_at"]
