from django.urls import path
from . import views

urlpatterns = [
    path("telegram-offers/", views.telegram_offer_ingest, name="telegram_offer_ingest"),
]
