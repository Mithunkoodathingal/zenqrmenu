from django.db import connection
from django.http import JsonResponse


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "ok"})
    except Exception:  # pragma: no cover - only when the database is down
        return JsonResponse({"status": "database_unavailable"}, status=503)


from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from .models import RuntimeConfig


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def runtime_config(request):
    """Public, read-only feature switches. Only Django admin can change these values."""
    cfg = RuntimeConfig.current()
    enabled = bool(cfg.demo_mode_enabled)
    return Response({
        "demo_mode_enabled": enabled,
        "demo_diner_enabled": enabled and cfg.demo_diner_enabled,
        "demo_restaurant_enabled": enabled and cfg.demo_restaurant_enabled,
        "demo_discovery_enabled": enabled and cfg.demo_discovery_enabled,
    })
