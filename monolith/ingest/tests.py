from django.test import TestCase


class TelegramIngestTests(TestCase):
    def test_telegram_ingest_creates_offer(self):
        response = self.client.post(
            "/api/ingest/telegram-offers/",
            data={
                "chat_id": "1",
                "message_id": "2",
                "title": "Telegram corn",
                "category": "Corn",
                "offer_type": "sell",
                "price": "900",
                "amount": 20,
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
