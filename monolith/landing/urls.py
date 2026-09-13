from django.urls import path
from . import views

urlpatterns = [
    path("", views.home_page, name="home_page"),
    path("landing/<slug:slug>/", views.landing_page_detail, name="landing_page_detail"),
]
