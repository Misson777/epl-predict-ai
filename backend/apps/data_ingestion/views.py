from django.http import JsonResponse
from requests import RequestException
from .provider import FootballDataClient

def competition(request):
    try:
        data = FootballDataClient().get_competition("PL")
        return JsonResponse({
            "provider": "football-data.org",
            "competition": data.get("name"),
            "code": data.get("code"),
            "area": data.get("area", {}).get("name"),
            "message": "Provider connection successful. This endpoint is a connectivity test.",
        })
    except RuntimeError as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    except RequestException as exc:
        return JsonResponse({
            "error": "Football data provider request failed",
            "detail": str(exc),
        }, status=502)
