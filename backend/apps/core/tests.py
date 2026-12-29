from django.db import OperationalError
from django.test import TestCase
from rest_framework.test import APIClient
from unittest.mock import patch


class HealthEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_reports_application_and_database_available(self):
        response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "status": "ok",
                "service": "epl-predict-api",
                "dependencies": {"database": "available"},
            },
        )

    @patch("apps.core.views.connection.ensure_connection", side_effect=OperationalError)
    def test_reports_database_unavailable_with_service_unavailable(self, _ensure):
        response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "error")
        self.assertEqual(response.json()["dependencies"]["database"], "unavailable")
