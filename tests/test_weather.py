from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
import requests

from meteo_assistant import weather as w
from tests.conftest import FakeResponse

TZ = ZoneInfo("Africa/Casablanca")


def _slot(hour, temp, hum=70, wind=5.0, pop=0.0, rain=None, desc="ciel dégagé", day=6):
    ts = int(datetime(2026, 12, day, hour, tzinfo=TZ).timestamp())
    s = {
        "dt": ts,
        "main": {"temp": temp, "temp_min": temp - 0.5, "temp_max": temp + 0.5, "humidity": hum},
        "wind": {"speed": wind},
        "pop": pop,
        "weather": [{"description": desc}],
    }
    if rain is not None:
        s["rain"] = {"3h": rain}
    return s


OWM_PAYLOAD = {
    "list": [
        _slot(7, 13.0, hum=80, wind=3.0, pop=0.2, desc="nuageux"),
        _slot(10, 16.0, hum=70, wind=5.0, pop=0.6, rain=1.2),
        _slot(13, 19.0, hum=60, wind=8.0, pop=0.3, rain=0.8),
        _slot(16, 18.0, hum=62, wind=6.0),
        _slot(7, 30.0, day=7),  # demain : doit être ignoré
    ],
    "city": {"name": "Casablanca", "timezone": 3600},
}

OPEN_METEO_PAYLOAD = {
    "current": {"temperature_2m": 15.3, "relative_humidity_2m": 77, "wind_speed_10m": 12.0, "weather_code": 3},
    "daily": {
        "time": ["2026-12-06"],
        "temperature_2m_max": [19.4],
        "temperature_2m_min": [11.2],
        "precipitation_sum": [2.5],
        "precipitation_probability_max": [65],
        "uv_index_max": [3.4],
        "wind_speed_10m_max": [24.1],
        "weather_code": [61],
    },
}


def test_parse_openweathermap_aggregates_today_slots():
    out = w.parse_openweathermap(OWM_PAYLOAD, "Africa/Casablanca", "Casablanca", today=date(2026, 12, 6))
    assert out["source"] == "openweathermap"
    assert out["temp_current"] == 13.0
    assert out["temp_min"] == 12.5
    assert out["temp_max"] == 19.5  # 30 °C de demain ignoré
    assert out["humidity"] == 68
    assert out["wind_kmh"] == 28.8  # 8 m/s * 3.6
    assert out["rain_mm"] == 2.0
    assert out["rain_prob"] == 60
    assert out["description"] == "nuageux"
    assert out["uv_max"] is None


def test_parse_open_meteo():
    out = w.parse_open_meteo(OPEN_METEO_PAYLOAD, "Casablanca")
    assert out == {
        "date": "2026-12-06",
        "city": "Casablanca",
        "source": "open-meteo",
        "temp_current": 15.3,
        "temp_min": 11.2,
        "temp_max": 19.4,
        "humidity": 77,
        "wind_kmh": 24.1,
        "rain_mm": 2.5,
        "rain_prob": 65,
        "uv_max": 3.4,
        "description": "pluie faible",
        "weather_code": 61,
    }


def test_same_normalized_keys_for_both_sources():
    a = w.parse_openweathermap(OWM_PAYLOAD, "Africa/Casablanca", "C", today=date(2026, 12, 6))
    b = w.parse_open_meteo(OPEN_METEO_PAYLOAD, "C")
    assert set(a) == set(b)


def test_wmo_description():
    assert w.wmo_description(0) == "ciel dégagé"
    assert w.wmo_description(95) == "orage"
    assert w.wmo_description(None) == "conditions inconnues"


def test_owm_ok_adds_uv_from_open_meteo(monkeypatch, settings):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(url)
        if "openweathermap" in url:
            assert params["appid"] == settings.weather_api_key and params["units"] == "metric"
            return FakeResponse(200, OWM_PAYLOAD)
        assert params["daily"] == "uv_index_max"
        return FakeResponse(200, {"daily": {"uv_index_max": [6.2]}})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(w, "parse_openweathermap", _parse_fixed)
    out = w.get_weather(settings)
    assert out["source"] == "openweathermap"
    assert out["uv_max"] == 6.2
    assert len(calls) == 2


_real_parse = w.parse_openweathermap


def _parse_fixed(d, tz, c):
    return _real_parse(d, tz, c, today=date(2026, 12, 6))


@pytest.mark.parametrize("status", [401, 429, 500, "timeout"])
def test_fallback_owm_to_open_meteo(monkeypatch, settings, status):
    owm_calls = {"n": 0}

    def fake_get(url, params=None, timeout=None):
        if "openweathermap" in url:
            owm_calls["n"] += 1
            if status == "timeout":
                raise requests.Timeout("délai dépassé")
            return FakeResponse(status, {"message": "err"})
        return FakeResponse(200, OPEN_METEO_PAYLOAD)

    monkeypatch.setattr(requests, "get", fake_get)
    out = w.get_weather(settings)
    assert out["source"] == "open-meteo"
    # 401 : pas de nouvel essai ; 429/5xx/timeout : 3 essais avec backoff
    assert owm_calls["n"] == (1 if status == 401 else 3)


def test_all_weather_sources_down(monkeypatch, settings):
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(503, {}))
    with pytest.raises(w.WeatherError):
        w.get_weather(settings)


def test_uv_failure_gives_none(monkeypatch, settings):
    def fake_get(url, params=None, timeout=None):
        if "openweathermap" in url:
            return FakeResponse(200, OWM_PAYLOAD)
        raise requests.ConnectionError("down")

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(w, "parse_openweathermap", _parse_fixed)
    assert w.get_weather(settings)["uv_max"] is None


def test_api_key_never_logged(monkeypatch, settings, caplog):
    def fake_get(url, params=None, timeout=None):
        raise requests.ConnectionError(f"https://api.openweathermap.org/x?appid={settings.weather_api_key}")

    monkeypatch.setattr(requests, "get", fake_get)
    with caplog.at_level("DEBUG", logger="meteo_assistant"):
        with pytest.raises(w.WeatherError):
            w.get_weather(settings)
    assert settings.weather_api_key not in caplog.text


def test_simulated_weather_shape():
    out = w.simulated_weather("X", date(2026, 7, 1))
    assert set(out) == set(w.parse_open_meteo(OPEN_METEO_PAYLOAD, "X"))
