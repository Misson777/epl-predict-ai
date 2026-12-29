from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import Client, SimpleTestCase, override_settings

from .provider import (
    FootballDataClient,
    ProviderConfigurationError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTimeoutError,
)


class FootballDataClientTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @override_settings(FOOTBALL_DATA_TOKEN="")
    def test_missing_token_raises_configuration_error(self):
        with self.assertRaises(ProviderConfigurationError):
            FootballDataClient()

    @override_settings(FOOTBALL_DATA_TOKEN="test-token")
    @patch("apps.data_ingestion.provider.requests.Session.get")
    def test_successful_competition_response(self, mock_get):
        expected = {
            "name": "Premier League",
            "code": "PL",
            "area": {"name": "England"},
        }
        response = Mock(status_code=200)
        response.json.return_value = expected
        mock_get.return_value = response
        client = FootballDataClient()

        result = client.get_competition()

        self.assertEqual(result, expected)
        self.assertEqual(
            client.session.headers["X-Auth-Token"],
            "test-token",
        )
        self.assertEqual(mock_get.call_args.kwargs["timeout"], (5, 20))
        self.assertFalse(mock_get.call_args.kwargs["allow_redirects"])

    @override_settings(FOOTBALL_DATA_TOKEN="test-token")
    @patch("apps.data_ingestion.provider.requests.Session.get")
    def test_rate_limit_raises_provider_rate_limit_error(self, mock_get):
        mock_get.return_value = Mock(status_code=429)

        with self.assertRaises(ProviderRateLimitError):
            FootballDataClient().get_competition()

    @override_settings(FOOTBALL_DATA_TOKEN="test-token")
    @patch("apps.data_ingestion.provider.requests.Session.get")
    def test_http_failure_does_not_expose_provider_response(self, mock_get):
        mock_get.return_value = Mock(status_code=401)

        with self.assertRaises(ProviderRequestError) as raised:
            FootballDataClient().get_competition()

        self.assertNotIn("test-token", str(raised.exception))

    @override_settings(FOOTBALL_DATA_TOKEN="test-token")
    @patch(
        "apps.data_ingestion.provider.requests.Session.get",
        side_effect=requests.Timeout("sensitive request detail"),
    )
    def test_timeout_is_reported_without_request_details(self, _mock_get):
        with self.assertRaises(ProviderTimeoutError) as raised:
            FootballDataClient().get_competition()

        self.assertNotIn("sensitive request detail", str(raised.exception))

    @override_settings(FOOTBALL_DATA_TOKEN="test-token")
    @patch("apps.data_ingestion.provider.requests.Session.get")
    def test_invalid_json_and_invalid_schema_are_rejected(self, mock_get):
        invalid_json = Mock(status_code=200)
        invalid_json.json.side_effect = ValueError("bad JSON")
        mock_get.return_value = invalid_json
        with self.assertRaises(ProviderResponseError):
            FootballDataClient().get_competition()

        invalid_schema = Mock(status_code=200)
        invalid_schema.json.return_value = {"name": "Premier League"}
        mock_get.return_value = invalid_schema
        with self.assertRaises(ProviderResponseError):
            FootballDataClient().get_competition()

    @override_settings(FOOTBALL_DATA_TOKEN="test-token")
    def test_invalid_competition_code_is_rejected(self):
        client = FootballDataClient()

        with self.assertRaises(ValueError):
            client.get_competition("../PL")

    @override_settings(
        FOOTBALL_DATA_TOKEN="",
        FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED=True,
    )
    def test_api_reports_missing_credentials_without_exposing_details(self):
        response = Client().get("/api/provider/competition/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(),
            {"error": "Football data provider is not configured."},
        )

    @override_settings(
        FOOTBALL_DATA_TOKEN="test-token",
        FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED=True,
    )
    @patch("apps.data_ingestion.provider.requests.Session.get")
    def test_api_returns_selected_competition_fields(self, mock_get):
        response_data = {
            "name": "Premier League",
            "code": "PL",
            "area": None,
            "unreturned_field": "ignored",
        }
        provider_response = Mock(status_code=200)
        provider_response.json.return_value = response_data
        mock_get.return_value = provider_response

        response = Client().get("/api/provider/competition/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "provider": "football-data.org",
                "competition": "Premier League",
                "code": "PL",
                "area": None,
                "message": (
                    "Provider connection successful. "
                    "This endpoint is a connectivity test."
                ),
            },
        )

    @override_settings(
        FOOTBALL_DATA_TOKEN="test-token",
        FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED=True,
    )
    @patch(
        "apps.data_ingestion.provider.requests.Session.get",
        side_effect=requests.Timeout("sensitive request detail"),
    )
    def test_api_timeout_does_not_expose_provider_request_details(self, _mock_get):
        response = Client().get("/api/provider/competition/")

        self.assertEqual(response.status_code, 504)
        self.assertNotIn("sensitive request detail", response.content.decode())
        self.assertNotIn("test-token", response.content.decode())

    @override_settings(FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED=False)
    @patch("apps.data_ingestion.provider.requests.Session.get")
    def test_disabled_provider_endpoint_returns_unavailable_without_request(
        self, mock_get
    ):
        response = Client().get("/api/provider/competition/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(),
            {"error": "Football data provider endpoint is unavailable."},
        )
        mock_get.assert_not_called()

    @override_settings(
        FOOTBALL_DATA_TOKEN="test-token",
        FOOTBALL_DATA_PROVIDER_ENDPOINT_ENABLED=True,
    )
    @patch(
        "apps.data_ingestion.views.ProviderEndpointThrottle.THROTTLE_RATES",
        {"provider": "2/minute"},
    )
    @patch("apps.data_ingestion.provider.requests.Session.get")
    def test_provider_endpoint_throttles_requests(self, mock_get):
        provider_response = Mock(status_code=200)
        provider_response.json.return_value = {
            "name": "Premier League",
            "code": "PL",
            "area": {"name": "England"},
        }
        mock_get.return_value = provider_response
        client = Client()

        responses = [
            client.get(
                "/api/provider/competition/",
                REMOTE_ADDR="192.0.2.20",
            )
            for _ in range(3)
        ]

        self.assertEqual(
            [response.status_code for response in responses],
            [200, 200, 429],
        )
        self.assertEqual(mock_get.call_count, 2)
