import re

import requests
from django.conf import settings

BASE_URL = "https://api.football-data.org/v4"
REQUEST_TIMEOUT = (5, 20)


class ProviderError(Exception):
    """Base error for safe handling of provider failures."""


class ProviderConfigurationError(ProviderError):
    pass


class ProviderRateLimitError(ProviderError):
    pass


class ProviderTimeoutError(ProviderError):
    pass


class ProviderResponseError(ProviderError):
    pass


class ProviderRequestError(ProviderError):
    pass


class FootballDataClient:
    def __init__(self):
        if not settings.FOOTBALL_DATA_TOKEN:
            raise ProviderConfigurationError("FOOTBALL_DATA_TOKEN is not configured.")
        self.session = requests.Session()
        self.session.headers.update({
            "X-Auth-Token": settings.FOOTBALL_DATA_TOKEN,
            "Accept": "application/json",
        })

    def get_competition(self, code: str = "PL") -> dict:
        if not re.fullmatch(r"[A-Z0-9]{2,6}", code):
            raise ValueError(
                "Competition code must contain 2 to 6 uppercase letters or digits."
            )

        try:
            response = self.session.get(
                f"{BASE_URL}/competitions/{code}",
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            raise ProviderTimeoutError(
                "Football data provider request timed out."
            ) from exc
        except requests.RequestException as exc:
            raise ProviderRequestError("Football data provider request failed.") from exc

        if response.status_code == 429:
            raise ProviderRateLimitError("Football data provider rate limit exceeded.")
        if not 200 <= response.status_code < 300:
            raise ProviderRequestError(
                f"Football data provider returned HTTP {response.status_code}."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderResponseError(
                "Football data provider returned invalid JSON."
            ) from exc

        if not isinstance(data, dict):
            raise ProviderResponseError("Football data provider returned an invalid response.")
        if not isinstance(data.get("name"), str) or not data["name"].strip():
            raise ProviderResponseError("Football data provider response is missing a name.")
        if not isinstance(data.get("code"), str) or not data["code"].strip():
            raise ProviderResponseError("Football data provider response is missing a code.")
        area = data.get("area")
        if area is not None and (
            not isinstance(area, dict)
            or ("name" in area and not isinstance(area["name"], str))
        ):
            raise ProviderResponseError("Football data provider returned an invalid area.")

        return data
