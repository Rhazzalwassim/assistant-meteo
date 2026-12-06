"""Fixtures communes : aucune requête réseau réelle n'est possible pendant les tests."""
from __future__ import annotations

import json

import pytest
import requests

from meteo_assistant.config import Settings


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload) if payload is not None else ""

    def json(self):
        if self._payload is None:
            raise ValueError("pas de JSON")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Toute tentative d'appel réseau non simulée fait échouer le test."""

    def blocked(*a, **k):
        raise AssertionError("Appel réseau réel interdit dans les tests")

    monkeypatch.setattr(requests, "get", blocked)
    monkeypatch.setattr(requests, "post", blocked)
    monkeypatch.setattr(requests.Session, "request", blocked)
    # Pas d'attente réelle (backoff, 429...)
    import importlib

    for name in ("weather", "generator", "sender"):
        try:
            mod = importlib.import_module(f"meteo_assistant.{name}")
        except ImportError:
            continue
        monkeypatch.setattr(mod, "_sleep", lambda s: None)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        gemini_api_key="TEST-GEMINI-KEY-123",
        gemini_model="gemini-test",
        channel="console",
        infobip_base_url="https://abc123.api.infobip.com",
        infobip_api_key="TEST-INFOBIP-KEY-456",
        infobip_whatsapp_sender="447860099299",
        whatsapp_to="212600000000",
        weather_api_key="TEST-OWM-KEY-789",
        city_name="Casablanca",
        timezone="Africa/Casablanca",
        db_path=str(tmp_path / "test.db"),
        retry_wait_429=0,
    )


@pytest.fixture
def weather():
    return {
        "date": "2026-12-06",
        "city": "Casablanca",
        "source": "open-meteo",
        "temp_current": 16.0,
        "temp_min": 12.0,
        "temp_max": 20.0,
        "humidity": 70,
        "wind_kmh": 18.0,
        "rain_mm": 0.0,
        "rain_prob": 10,
        "uv_max": 3.0,
        "description": "ciel dégagé",
        "weather_code": 0,
    }
