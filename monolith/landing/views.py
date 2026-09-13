from django.shortcuts import get_object_or_404, render

from .models import LandingPage


def home_page(request):
    pages = LandingPage.objects.filter(is_published=True)
    return render(request, "landing/home.html", {"pages": pages})


def landing_page_detail(request, slug: str):
    page = get_object_or_404(LandingPage, slug=slug, is_published=True)
    return render(request, "landing/page.html", {"page": page})
