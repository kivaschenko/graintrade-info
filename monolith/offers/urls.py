from django.urls import path
from . import views

urlpatterns = [
    path("offers/new/", views.offer_create_page, name="offer_create_page"),
    path("offers/search/", views.offer_search_page, name="offer_search_page"),
    path("offers/<slug:slug>/", views.offer_detail_page, name="offer_detail_page"),
    path("api/offers/", views.offers_api, name="offers_api"),
]
