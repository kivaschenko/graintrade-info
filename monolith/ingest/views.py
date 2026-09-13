import json
from decimal import Decimal
import os

from django.db import IntegrityError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from offers.embeddings import text_to_embedding
from offers.models import Category, Offer
from notifications.services import dispatch_new_offer

from .models import TelegramIngestLog


@csrf_exempt
@require_POST
def telegram_offer_ingest(request: HttpRequest):
    expected_token = os.getenv("TELEGRAM_INGEST_TOKEN", "")
    incoming_token = request.headers.get("X-Ingest-Token", "")
    if expected_token and incoming_token != expected_token:
        return JsonResponse({"error": "unauthorized"}, status=401)

    payload = json.loads(request.body.decode("utf-8"))
    chat_id = str(payload.get("chat_id", ""))
    message_id = str(payload.get("message_id", ""))
    if not chat_id or not message_id:
        return JsonResponse({"error": "chat_id and message_id required"}, status=400)

    try:
        category_name = payload.get("category", "General")
        category, _ = Category.objects.get_or_create(name=category_name)
        offer = Offer(
            category=category,
            offer_type=payload.get("offer_type", "sell"),
            title=payload.get("title") or payload.get("message", "Telegram offer")[:150],
            description=payload.get("description") or payload.get("message", ""),
            price=Decimal(str(payload.get("price", "0"))),
            currency=payload.get("currency", "UAH").upper(),
            amount=int(payload.get("amount", 0)),
            measure=payload.get("measure", "metric ton"),
            terms_delivery=payload.get("terms_delivery", ""),
            country=payload.get("country", "Ukraine"),
            region=payload.get("region", ""),
            latitude=payload.get("latitude"),
            longitude=payload.get("longitude"),
            source="telegram",
            external_ref=f"{chat_id}:{message_id}",
        )
        offer.embedding = text_to_embedding(f"{offer.title} {offer.description}")
        offer.save()
        TelegramIngestLog.objects.create(
            chat_id=chat_id,
            message_id=message_id,
            raw_payload=payload,
            created_offer_slug=offer.slug,
        )
    except IntegrityError:
        return JsonResponse({"status": "duplicate"}, status=200)

    dispatch_new_offer(offer)
    return JsonResponse({"status": "created", "slug": offer.slug}, status=201)
