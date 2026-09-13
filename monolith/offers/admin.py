from django.contrib import admin

from .models import Category, Offer


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("id", "slug", "offer_type", "category", "price", "currency", "country", "created_at")
    list_filter = ("offer_type", "currency", "country", "source")
    search_fields = ("title", "description", "slug", "external_ref")
    prepopulated_fields = {"slug": ("title",)}
