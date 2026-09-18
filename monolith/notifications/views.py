import os

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .services import dispatch_analytics_report


@csrf_exempt
@require_POST
def analytics_report(request: HttpRequest):
    expected = os.getenv("ANALYTICS_REPORT_TOKEN", "")
    if expected and request.headers.get("X-Report-Token", "") != expected:
        return JsonResponse({"error": "unauthorized"}, status=401)

    return JsonResponse({"status": "sent", "report": dispatch_analytics_report()})
