"""Récupération de la météo du jour (100 % déterministe, aucune IA).

Source principale : OpenWeatherMap (prévisions par créneaux de 3 h).
Secours automatique : Open-Meteo (sans clé) si OWM échoue (401, 429, 5xx, timeout...).
Les deux sources renvoient le MÊME dictionnaire normalisé :

    {
      "date": "2026-12-06", "city": "Casablanca", "source": "openweathermap" | "open-meteo" | "simulated",
      "temp_current": 17.2, "temp_min": 12.1, "temp_max": 19.8,
      "humidity": 72, "wind_kmh": 21.6, "rain_mm": 0.0, "rain_prob": 10,
      "uv_max": 4.1 | None, "description": "ciel dégagé", "weather_code": 0 | None
    }
"""
from __future__ import annotations

import logging
import random
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import requests

from .config import Settings

log = logging.getLogger("meteo_assistant.weather")

OWM_URL = "https://api.openweathermap.org/data/2.5/forecast"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
MAX_TRIES = 3
BACKOFF_BASE = 1.0  # secondes : 1 s, 2 s, ...

_sleep = time.sleep  # remplaçable dans les tests

# Codes météo WMO (utilisés par Open-Meteo) -> description française
WMO_CODES_FR = {
    0: "ciel dégagé",
    1: "principalement dégagé",
    2: "partiellement nuageux",
    3: "couvert",
    45: "brouillard",
    48: "brouillard givrant",
    51: "bruine légère",
    53: "bruine modérée",
    55: "bruine dense",
    56: "bruine verglaçante légère",
    57: "bruine verglaçante dense",
    61: "pluie faible",
    63: "pluie modérée",
    65: "pluie forte",
    66: "pluie verglaçante légère",
    67: "pluie verglaçante forte",
    71: "neige faible",
    73: "neige modérée",
    75: "neige forte",
    77: "grains de neige",
    80: "averses faibles",
    81: "averses modérées",
    82: "averses violentes",
    85: "averses de neige faibles",
    86: "averses de neige fortes",
    95: "orage",
    96: "orage avec grêle faible",
    99: "orage avec grêle forte",
}


class WeatherError(Exception):
    """Aucune source météo n'a pu fournir de données."""


class _NonRetryable(Exception):
    pass


def wmo_description(code: int | None) -> str:
    if code is None:
        return "conditions inconnues"
    return WMO_CODES_FR.get(int(code), f"code météo {code}")


def _get_json(url: str, params: dict, timeout: float, label: str, settings: Settings) -> dict:
    """GET avec 3 essais + backoff exponentiel. 401/403/404 : pas de nouvel essai."""
    last_exc: Exception | None = None
    for attempt in range(1, MAX_TRIES + 1):
        try:
            resp = requests.get(url, params=params, timeout=timeout)
            if resp.status_code in (401, 403, 404):
                raise _NonRetryable(f"{label}: HTTP {resp.status_code}")
            if resp.status_code == 429 or resp.status_code >= 500:
                raise requests.HTTPError(f"{label}: HTTP {resp.status_code}")
            resp.raise_for_status()
            return resp.json()
        except _NonRetryable as exc:
            log.warning("%s", settings.mask(str(exc)))
            raise
        except (requests.RequestException, ValueError) as exc:
            last_exc = exc
            log.warning("%s essai %d/%d échoué : %s", label, attempt, MAX_TRIES, settings.mask(str(exc)))
            if attempt < MAX_TRIES:
                _sleep(BACKOFF_BASE * 2 ** (attempt - 1))
    raise requests.RequestException(f"{label}: échec après {MAX_TRIES} essais ({settings.mask(str(last_exc))})")


# ---------------------------------------------------------------- OpenWeatherMap
def parse_openweathermap(data: dict, tz_name: str, city: str, today: date | None = None) -> dict:
    """Agrège les créneaux de 3 h du jour (dans le fuseau tz_name)."""
    tz = ZoneInfo(tz_name)
    slots = data.get("list") or []
    if not slots:
        raise ValueError("OpenWeatherMap : liste de prévisions vide")
    today = today or datetime.now(tz).date()

    def local_date(item):
        return datetime.fromtimestamp(item["dt"], tz=timezone.utc).astimezone(tz).date()

    day_slots = [s for s in slots if local_date(s) == today]
    if not day_slots:  # fin de journée : on prend les 8 prochains créneaux (24 h)
        day_slots = slots[:8]

    temps = [s["main"]["temp"] for s in day_slots]
    mins = [s["main"].get("temp_min", s["main"]["temp"]) for s in day_slots]
    maxs = [s["main"].get("temp_max", s["main"]["temp"]) for s in day_slots]
    hums = [s["main"].get("humidity", 0) for s in day_slots]
    winds = [s.get("wind", {}).get("speed", 0.0) * 3.6 for s in day_slots]
    rain = sum((s.get("rain") or {}).get("3h", 0.0) for s in day_slots)
    pop = max(s.get("pop", 0.0) for s in day_slots) * 100
    first = day_slots[0]
    weather0 = (first.get("weather") or [{}])[0]

    return {
        "date": today.isoformat(),
        "city": city,
        "source": "openweathermap",
        "temp_current": round(float(temps[0]), 1),
        "temp_min": round(float(min(mins + temps)), 1),
        "temp_max": round(float(max(maxs + temps)), 1),
        "humidity": round(sum(hums) / len(hums)),
        "wind_kmh": round(float(max(winds)), 1),
        "rain_mm": round(float(rain), 1),
        "rain_prob": round(pop),
        "uv_max": None,
        "description": weather0.get("description", "conditions inconnues"),
        "weather_code": None,
    }


def fetch_openweathermap(settings: Settings) -> dict:
    if not settings.weather_api_key:
        raise _NonRetryable("OpenWeatherMap : WEATHER_API_KEY absente")
    params = {
        "lat": settings.latitude,
        "lon": settings.longitude,
        "appid": settings.weather_api_key,
        "units": "metric",
        "lang": "fr",
    }
    data = _get_json(OWM_URL, params, settings.http_timeout, "OpenWeatherMap", settings)
    weather = parse_openweathermap(data, settings.timezone, settings.city_name)
    weather["uv_max"] = fetch_uv_only(settings)
    return weather


def fetch_uv_only(settings: Settings) -> float | None:
    """Appel Open-Meteo léger pour l'indice UV max (OWM ne le fournit pas). None si échec."""
    try:
        resp = requests.get(
            OPEN_METEO_URL,
            params={
                "latitude": settings.latitude,
                "longitude": settings.longitude,
                "daily": "uv_index_max",
                "forecast_days": 1,
                "timezone": settings.timezone,
            },
            timeout=settings.http_timeout,
        )
        resp.raise_for_status()
        val = resp.json()["daily"]["uv_index_max"][0]
        return None if val is None else round(float(val), 1)
    except Exception as exc:  # noqa: BLE001 - l'UV est optionnel
        log.warning("UV indisponible (catégorie UV désactivée) : %s", settings.mask(str(exc)))
        return None


# ---------------------------------------------------------------- Open-Meteo
def parse_open_meteo(data: dict, city: str) -> dict:
    cur = data.get("current") or {}
    daily = data.get("daily") or {}

    def d(key, default=None):
        vals = daily.get(key) or [default]
        return vals[0] if vals[0] is not None else default

    if not daily.get("time"):
        raise ValueError("Open-Meteo : bloc 'daily' absent")
    code = d("weather_code", cur.get("weather_code"))
    uv = d("uv_index_max")
    return {
        "date": daily["time"][0],
        "city": city,
        "source": "open-meteo",
        "temp_current": round(float(cur.get("temperature_2m", d("temperature_2m_max", 0.0))), 1),
        "temp_min": round(float(d("temperature_2m_min", 0.0)), 1),
        "temp_max": round(float(d("temperature_2m_max", 0.0)), 1),
        "humidity": round(float(cur.get("relative_humidity_2m", 0))),
        "wind_kmh": round(float(d("wind_speed_10m_max", cur.get("wind_speed_10m", 0.0))), 1),
        "rain_mm": round(float(d("precipitation_sum", 0.0)), 1),
        "rain_prob": round(float(d("precipitation_probability_max", 0))),
        "uv_max": None if uv is None else round(float(uv), 1),
        "description": wmo_description(code),
        "weather_code": None if code is None else int(code),
    }


def fetch_open_meteo(settings: Settings) -> dict:
    params = {
        "latitude": settings.latitude,
        "longitude": settings.longitude,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,"
        "precipitation_probability_max,uv_index_max,wind_speed_10m_max,weather_code",
        "forecast_days": 1,
        "timezone": settings.timezone,
    }
    data = _get_json(OPEN_METEO_URL, params, settings.http_timeout, "Open-Meteo", settings)
    return parse_open_meteo(data, settings.city_name)


# ---------------------------------------------------------------- Point d'entrée
def get_weather(settings: Settings) -> dict:
    """OWM d'abord, Open-Meteo en secours. Lève WeatherError si les deux échouent."""
    try:
        w = fetch_openweathermap(settings)
        log.info("Météo récupérée via OpenWeatherMap : %s", w)
        return w
    except Exception as exc:  # noqa: BLE001
        log.warning("OpenWeatherMap indisponible -> bascule sur Open-Meteo (%s)", settings.mask(str(exc)))
    try:
        w = fetch_open_meteo(settings)
        log.info("Météo récupérée via Open-Meteo : %s", w)
        return w
    except Exception as exc:  # noqa: BLE001
        log.error("Open-Meteo indisponible : %s", settings.mask(str(exc)))
        raise WeatherError("Aucune source météo disponible") from exc


def simulated_weather(city: str = "Casablanca", day: date | None = None, rng: random.Random | None = None) -> dict:
    """Météo aléatoire mais plausible (tests, --fake-weather, simulate_year)."""
    rng = rng or random.Random()
    day = day or date.today()
    # Saisonnalité simple : plus chaud en juillet/août
    season = -abs((day.timetuple().tm_yday - 200) / 183)  # 0 en été, -1 en hiver
    tmax = round(26 + 10 * season + rng.uniform(-4, 6), 1)
    tmin = round(tmax - rng.uniform(5, 10), 1)
    rain_prob = rng.choice([0, 0, 5, 10, 20, 30, 45, 60, 80, 95])
    rain_mm = round(rng.uniform(1, 15), 1) if rain_prob >= 45 and rng.random() < 0.7 else 0.0
    code = 61 if rain_mm >= 1 else rng.choice([0, 1, 2, 3])
    return {
        "date": day.isoformat(),
        "city": city,
        "source": "simulated",
        "temp_current": round(tmin + 2, 1),
        "temp_min": tmin,
        "temp_max": tmax,
        "humidity": rng.randint(40, 95),
        "wind_kmh": round(rng.uniform(3, 45), 1),
        "rain_mm": rain_mm,
        "rain_prob": rain_prob,
        "uv_max": round(rng.uniform(1, 11), 1),
        "description": wmo_description(code),
        "weather_code": code,
    }
