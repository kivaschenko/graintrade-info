from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("", include("core.urls")),
    path("admin/", admin.site.urls),
    path("", include("landing.urls")),
    path("", include("offers.urls")),
    path("api/ingest/", include("ingest.urls")),
    path("api/notifications/", include("notifications.urls")),
]
