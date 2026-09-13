from __future__ import annotations

import json
from decimal import Decimal

from django.db.models import Q
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from notifications.services import dispatch_analytics_report, dispatch_new_offer

from .embeddings import cosine_similarity, text_to_embedding
from .models import Category, Offer


def _serialize_offer(offer: Offer) -> dict:
    return {
        "id": offer.id,
        "slug": offer.slug,
        "category": offer.category.name,
        "offer_type": offer.offer_type,
        "title": offer.title,
        "description": offer.description,
        "price": str(offer.price),
        "currency": offer.currency,
        "amount": offer.amount,
        "measure": offer.measure,
        "terms_delivery": offer.terms_delivery,
        "country": offer.country,
        "region": offer.region,
        "latitude": float(offer.latitude) if offer.latitude is not None else None,
        "longitude": float(offer.longitude) if offer.longitude is not None else None,
        "created_at": offer.created_at.isoformat(),
    }


def home_redirect_context():
    return {"categories": Category.objects.all()}


def offer_create_page(request: HttpRequest):
    return render(request, "offers/new_offer.html", {"categories": Category.objects.all()})


def offer_search_page(request: HttpRequest):
    return render(request, "offers/search.html", {"categories": Category.objects.all()})


def offer_detail_page(request: HttpRequest, slug: str):
    offer = get_object_or_404(Offer.objects.select_related("category"), slug=slug)
    return render(request, "offers/detail.html", {"offer": offer})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def offers_api(request: HttpRequest):
    if request.method == "POST":
        payload = json.loads(request.body.decode("utf-8"))
        category_name = payload.get("category", "General")
        category, _ = Category.objects.get_or_create(name=category_name)
        offer = Offer(
            category=category,
            offer_type=payload.get("offer_type", "sell"),
            title=payload["title"],
            description=payload.get("description", ""),
            price=Decimal(str(payload.get("price", "0"))),
            currency=payload.get("currency", "UAH").upper(),
            amount=int(payload.get("amount", 0)),
            measure=payload.get("measure", "metric ton"),
            terms_delivery=payload.get("terms_delivery", ""),
            address=payload.get("address", ""),
            country=payload.get("country", "Ukraine"),
            region=payload.get("region", ""),
            latitude=payload.get("latitude"),
            longitude=payload.get("longitude"),
            source=payload.get("source", "web"),
            external_ref=payload.get("external_ref", ""),
        )
        offer.embedding = text_to_embedding(f"{offer.title} {offer.description}")
        offer.save()
        dispatch_new_offer(offer)
        return JsonResponse({"status": "created", "offer": _serialize_offer(offer)}, status=201)

    queryset = Offer.objects.select_related("category").all()
    if request.GET.get("category"):
        queryset = queryset.filter(category__name__iexact=request.GET["category"])
    if request.GET.get("offer_type"):
        queryset = queryset.filter(offer_type=request.GET["offer_type"])
    if request.GET.get("country"):
        queryset = queryset.filter(country__iexact=request.GET["country"])
    if request.GET.get("region"):
        queryset = queryset.filter(region__icontains=request.GET["region"])
    if request.GET.get("currency"):
        queryset = queryset.filter(currency__iexact=request.GET["currency"])
    if request.GET.get("terms_delivery"):
        queryset = queryset.filter(terms_delivery__icontains=request.GET["terms_delivery"])
    if request.GET.get("min_price"):
        queryset = queryset.filter(price__gte=Decimal(request.GET["min_price"]))
    if request.GET.get("max_price"):
        queryset = queryset.filter(price__lte=Decimal(request.GET["max_price"]))
    if request.GET.get("q"):
        query = request.GET["q"]
        queryset = queryset.filter(Q(title__icontains=query) | Q(description__icontains=query))
        query_embedding = text_to_embedding(query)
        ranked = sorted(
            list(queryset),
            key=lambda x: cosine_similarity(query_embedding, x.embedding or []),
            reverse=True,
        )
    else:
        ranked = list(queryset)

    limit = min(int(request.GET.get("limit", 50)), 100)
    return JsonResponse({"items": [_serialize_offer(o) for o in ranked[:limit]]})
