from django.test import TestCase

from .models import Category, Offer


class OfferModelTests(TestCase):
    def test_slug_unique_generation(self):
        category = Category.objects.create(name="Corn")
        first = Offer.objects.create(
            category=category,
            offer_type="sell",
            title="Best Corn",
            price=100,
            amount=10,
        )
        second = Offer.objects.create(
            category=category,
            offer_type="sell",
            title="Best Corn",
            price=120,
            amount=11,
        )
        self.assertNotEqual(first.slug, second.slug)


class OfferApiTests(TestCase):
    def test_offer_creation_api(self):
        response = self.client.post(
            "/api/offers/",
            data={
                "title": "Wheat offer",
                "category": "Wheat",
                "offer_type": "buy",
                "price": "1000.50",
                "amount": 15,
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertIn("offer", response.json())
