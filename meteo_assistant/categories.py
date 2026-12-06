"""Choix DÉTERMINISTE de la catégorie du conseil (aucune IA ici).

Règles :
  * « protection contre la pluie » seulement si probabilité >= 40 % ou pluie >= 1 mm ;
  * « protection solaire/UV » seulement si l'UV est connu et >= 5 ;
  * « hydratation » prioritaire si la température max >= 28 °C ;
  * parmi les catégories valides : la moins utilisée sur 30 jours,
    puis la moins récemment utilisée, puis l'ordre de la liste ;
  * jamais la même catégorie que la veille.
"""
from __future__ import annotations

from datetime import date, timedelta

HEALTH = "santé et bien-être"
CLOTHES = "vêtements"
OUTDOOR = "activités extérieures"
TRANSPORT = "transport et déplacements"
HYDRATION = "hydratation"
RAIN = "protection contre la pluie"
UV = "protection solaire/UV"
DAILY = "vie quotidienne"

CATEGORIES = [HEALTH, CLOTHES, OUTDOOR, TRANSPORT, HYDRATION, RAIN, UV, DAILY]

RAIN_PROB_MIN = 40
RAIN_MM_MIN = 1.0
UV_MIN = 5.0
HOT_MAX = 28.0
WINDOW_DAYS = 30


def valid_categories(weather: dict) -> list[str]:
    cats = [HEALTH, CLOTHES, OUTDOOR, TRANSPORT, HYDRATION, DAILY]
    if (weather.get("rain_prob") or 0) >= RAIN_PROB_MIN or (weather.get("rain_mm") or 0) >= RAIN_MM_MIN:
        cats.append(RAIN)
    uv = weather.get("uv_max")
    if uv is not None and uv >= UV_MIN:
        cats.append(UV)
    return [c for c in CATEGORIES if c in cats]  # ordre canonique


def choose_category(weather: dict, history: list[dict], today: date | None = None) -> tuple[str, str]:
    """Renvoie (catégorie, raison).

    history : liste de {"date": "YYYY-MM-DD", "category": str} (messages déjà validés).
    """
    today = today or date.fromisoformat(weather["date"])
    yesterday = (today - timedelta(days=1)).isoformat()
    start = (today - timedelta(days=WINDOW_DAYS)).isoformat()

    yesterday_cat = next((h["category"] for h in history if h["date"] == yesterday), None)
    recent = [h for h in history if start <= h["date"] < today.isoformat()]

    candidates = [c for c in valid_categories(weather) if c != yesterday_cat]
    if not candidates:  # impossible en pratique (6 catégories toujours valides)
        candidates = [DAILY]

    if (weather.get("temp_max") or 0) >= HOT_MAX and HYDRATION in candidates:
        return HYDRATION, f"temp max {weather.get('temp_max')} °C >= {HOT_MAX} °C (prioritaire)"

    counts = {c: 0 for c in candidates}
    last_used = {c: "" for c in candidates}
    for h in recent:
        c = h["category"]
        if c in counts:
            counts[c] += 1
            last_used[c] = max(last_used[c], h["date"])

    best = min(candidates, key=lambda c: (counts[c], last_used[c], CATEGORIES.index(c)))
    return best, f"moins utilisée sur {WINDOW_DAYS} j ({counts[best]} fois), veille={yesterday_cat or 'aucune'}"
