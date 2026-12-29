from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .provider import (
    FootballDataClient,
    ProviderConfigurationError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)


class ProviderEndpointThrottle(AnonRateThrottle):
    scope = "provider"


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([ProviderEndpointThrottle])
def competition(request):
    if not settings.FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED:
        return Response(
            {"error": "Football data provider endpoint is unavailable."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    try:
        data = FootballDataClient().get_competition("PL")
        return Response(
            {
                "provider": "football-data.org",
                "competition": data["name"],
                "code": data["code"],
                "area": (data.get("area") or {}).get("name"),
                "message": (
                    "Provider connection successful. "
                    "This endpoint is a connectivity test."
                ),
            }
        )
    except ProviderConfigurationError:
        return Response(
            {"error": "Football data provider is not configured."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    except ProviderRateLimitError:
        return Response(
            {"error": "Football data provider rate limit exceeded."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    except ProviderTimeoutError:
        return Response(
            {"error": "Football data provider request timed out."},
            status=status.HTTP_504_GATEWAY_TIMEOUT,
        )
    except ProviderError:
        return Response(
            {"error": "Football data provider request failed."},
            status=status.HTTP_502_BAD_GATEWAY,
        )
