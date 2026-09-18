from __future__ import annotations

from django.db import models
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Offer(models.Model):
    OFFER_TYPES = (("sell", "Sell"), ("buy", "Buy"))
    SOURCE_TYPES = (("web", "Web"), ("telegram", "Telegram"), ("import", "Import"))

    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="offers")
    offer_type = models.CharField(max_length=10, choices=OFFER_TYPES)
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=190, unique=True, blank=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8, default="UAH")
    amount = models.PositiveIntegerField()
    measure = models.CharField(max_length=20, default="metric ton")
    terms_delivery = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=300, blank=True)
    country = models.CharField(max_length=150, default="Ukraine")
    region = models.CharField(max_length=150, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    source = models.CharField(max_length=20, choices=SOURCE_TYPES, default="web")
    external_ref = models.CharField(max_length=120, blank=True)
    embedding = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title)[:160] or "offer"
            candidate = base_slug
            index = 1
            while Offer.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                index += 1
                candidate = f"{base_slug}-{index}"
            self.slug = candidate
        super().save(*args, **kwargs)
