import requests
from django.conf import settings

BASE_URL = "https://api.football-data.org/v4"

class FootballDataClient:
    def __init__(self):
        if not settings.FOOTBALL_DATA_TOKEN:
            raise RuntimeError(
                "FOOTBALL_DATA_TOKEN is missing. Add it to the project-root .env file."
            )
        self.session = requests.Session()
        self.session.headers.update({
            "X-Auth-Token": settings.FOOTBALL_DATA_TOKEN,
            "Accept": "application/json",
        })

    def get_competition(self, code="PL"):
        response = self.session.get(
            f"{BASE_URL}/competitions/{code}",
            timeout=20,
        )
        response.raise_for_status()
        return response.json()
