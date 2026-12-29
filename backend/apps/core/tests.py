from unittest.mock import Mock, patch

from django.db import OperationalError
from django.test import TestCase
from rest_framework.test import APIClient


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

    @patch("apps.core.views.connection.cursor")
    def test_reports_database_query_failure_without_details(self, mock_cursor):
        cursor = Mock()
        cursor.execute.side_effect = OperationalError("sensitive database details")
        mock_cursor.return_value.__enter__.return_value = cursor

        response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "error")
        self.assertEqual(response.json()["dependencies"]["database"], "unavailable")
        self.assertNotIn("sensitive database details", response.content.decode())
        cursor.execute.assert_called_once_with("SELECT 1")
