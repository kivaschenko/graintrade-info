from __future__ import annotations

import json
import os
from datetime import timedelta
from urllib import request as urllib_request

from django.utils import timezone
from telegram import Bot

from offers.models import Offer

from .models import NotificationChannel, NotificationDelivery


def _send_to_channel(channel: NotificationChannel, text: str) -> tuple[str, str]:
    try:
        if channel.channel_type == "telegram":
            token = os.getenv("TELEGRAM_BOT_TOKEN", "")
            if not token:
                return "skipped", "TELEGRAM_BOT_TOKEN is not set"
            bot = Bot(token=token)
            bot.send_message(chat_id=channel.target, text=text)
            return "sent", "telegram delivered"

        if channel.channel_type == "webhook":
            payload = json.dumps({"text": text}).encode("utf-8")
            req = urllib_request.Request(
                channel.target,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib_request.urlopen(req, timeout=5) as resp:  # nosec B310
                body = resp.read().decode("utf-8")
                return "sent", body[:1000]

        return "skipped", "unknown channel"
    except Exception as exc:  # pragma: no cover
        return "failed", str(exc)


def dispatch_new_offer(offer: Offer):
    text = (
        f"New offer: {offer.title}\n"
        f"Type: {offer.offer_type}\n"
        f"Price: {offer.price} {offer.currency}\n"
        f"Amount: {offer.amount} {offer.measure}\n"
        f"Location: {offer.country} {offer.region}\n"
        f"URL: /offers/{offer.slug}/"
    )
    for channel in NotificationChannel.objects.filter(is_active=True):
        status, response_text = _send_to_channel(channel, text)
        NotificationDelivery.objects.create(
            channel=channel,
            kind="new_offer",
            payload={"slug": offer.slug},
            status=status,
            response_text=response_text,
        )


def dispatch_analytics_report() -> dict:
    since = timezone.now() - timedelta(hours=24)
    created_count = Offer.objects.filter(created_at__gte=since).count()
    buy_count = Offer.objects.filter(created_at__gte=since, offer_type="buy").count()
    sell_count = Offer.objects.filter(created_at__gte=since, offer_type="sell").count()

    text = (
        "Daily analytics report\n"
        f"Offers created: {created_count}\n"
        f"Buy offers: {buy_count}\n"
        f"Sell offers: {sell_count}"
    )
    delivered = 0
    for channel in NotificationChannel.objects.filter(is_active=True):
        status, response_text = _send_to_channel(channel, text)
        NotificationDelivery.objects.create(
            channel=channel,
            kind="analytics_report",
            payload={"created_count": created_count},
            status=status,
            response_text=response_text,
        )
        if status == "sent":
            delivered += 1

    return {
        "created_count": created_count,
        "buy_count": buy_count,
        "sell_count": sell_count,
        "delivered": delivered,
    }
