"""Rédaction du message : SEUL endroit du projet où l'IA intervient.

* construction du prompt (systemInstruction + contents) ;
* appel REST de Gemini (requests, clé dans l'en-tête x-goog-api-key, JSON imposé
  par responseSchema, SANS temperature/top_p/top_k) ;
* validation du JSON côté Python ; régénération si invalide ou trop proche
  d'un conseil des 365 derniers jours (avec un « angle » différent) ;
* fallback par modèles de texte si Gemini est indisponible ou si tous les essais échouent.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

import requests

from .config import Settings
from .similarity import max_similarity

log = logging.getLogger("meteo_assistant.generator")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_sleep = time.sleep  # remplaçable dans les tests

ANGLES = [
    "astuce pratique",
    "fait surprenant",
    "question au lecteur",
    "mini-défi du jour",
    "conseil pour le soir",
    "idée pour le trajet",
    "geste malin et économique",
    "conseil express en une minute",
]

JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "weather_summary": {"type": "STRING"},
        "advice": {"type": "STRING"},
        "category": {"type": "STRING"},
    },
    "required": ["weather_summary", "advice", "category"],
    "propertyOrdering": ["weather_summary", "advice", "category"],
}

SYSTEM_PROMPT = """Tu es un assistant météo amical qui envoie chaque matin un court message à un particulier.
Règles impératives :
- Écris dans la langue suivante : {language}.
- Le message complet (weather_summary + advice) fait de 3 à 5 lignes au maximum.
- Utilise au maximum 1 emoji dans tout le message.
- weather_summary : 1 ou 2 phrases qui résument la météo du jour à partir des données fournies, sans inventer de chiffres.
- advice : 1 ou 2 phrases, un seul conseil concret, original et utile, strictement dans la catégorie imposée et adapté à la météo du jour.
- Le conseil ne doit ni reprendre ni paraphraser un conseil de la liste « à ne pas répéter ».
- category : recopie exactement la catégorie imposée.
- Réponds uniquement avec un objet JSON {{"weather_summary": string, "advice": string, "category": string}}."""

USER_PROMPT = """Ville : {city}
Date : {weekday} {date}
Données météo du jour :
- description : {description}
- température actuelle : {temp_current} °C (min {temp_min} °C, max {temp_max} °C)
- humidité : {humidity} %
- vent max : {wind_kmh} km/h
- pluie prévue : {rain_mm} mm (probabilité max {rain_prob} %)
- indice UV max : {uv}

Catégorie imposée pour le conseil : {category}
Angle à adopter pour le conseil : {angle}

Conseils récents à NE PAS répéter (ni reformuler) :
{recent}{avoid_block}"""

AVOID_BLOCK = """

ATTENTION : ta proposition précédente était trop proche de ce conseil déjà envoyé :
« {too_close} »
Propose une idée réellement différente (autre action, autre moment de la journée, autre objet), avec l'angle « {angle} »."""


# ====================================================================== erreurs
class GeminiError(Exception):
    """Erreur d'appel Gemini. kind : quota | server | timeout | blocked | auth | not_found | network | bad_request."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


class InvalidOutput(Exception):
    """Le modèle a répondu, mais le JSON est invalide ou incomplet -> régénérer."""


# ====================================================================== prompt
def build_prompts(settings: Settings, weather: dict, category: str, recent: list[str], angle: str,
                  too_close: str | None = None) -> tuple[str, str]:
    system = SYSTEM_PROMPT.format(language=settings.language)
    recent_txt = "\n".join(f"- {a}" for a in recent[:20]) or "- (aucun pour l'instant)"
    user = USER_PROMPT.format(
        city=settings.city_name,
        date=weather["date"],
        weekday=JOURS_FR[date.fromisoformat(weather["date"]).weekday()],
        description=weather.get("description"),
        temp_current=weather.get("temp_current"),
        temp_min=weather.get("temp_min"),
        temp_max=weather.get("temp_max"),
        humidity=weather.get("humidity"),
        wind_kmh=weather.get("wind_kmh"),
        rain_mm=weather.get("rain_mm"),
        rain_prob=weather.get("rain_prob"),
        uv=weather.get("uv_max") if weather.get("uv_max") is not None else "inconnu",
        category=category,
        angle=angle,
        recent=recent_txt,
        avoid_block=AVOID_BLOCK.format(too_close=too_close, angle=angle) if too_close else "",
    )
    return system, user


def build_request_body(system: str, user: str) -> dict:
    """Corps REST generateContent. Volontairement SANS temperature / top_p / top_k."""
    return {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }


# ====================================================================== appel REST
def parse_gemini_response(data: dict) -> str:
    """Extrait candidates[0].content.parts[0].text ; lève GeminiError('blocked') sinon."""
    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "candidates vide")
        raise GeminiError("blocked", f"Réponse bloquée ou vide ({reason})")
    cand = candidates[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    if not text.strip():
        raise GeminiError("blocked", f"Réponse sans texte (finishReason={cand.get('finishReason')})")
    return text


def call_gemini(settings: Settings, system: str, user: str) -> str:
    url = GEMINI_URL.format(model=settings.gemini_model)
    headers = {"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"}
    try:
        resp = requests.post(url, headers=headers, json=build_request_body(system, user), timeout=settings.http_timeout)
    except requests.Timeout as exc:
        raise GeminiError("timeout", "Délai dépassé lors de l'appel Gemini") from exc
    except requests.RequestException as exc:
        raise GeminiError("network", settings.mask(f"Erreur réseau Gemini : {exc}")) from exc

    code = resp.status_code
    if code == 200:
        try:
            return parse_gemini_response(resp.json())
        except ValueError as exc:
            raise GeminiError("server", "Réponse HTTP 200 non JSON") from exc
    detail = settings.mask(resp.text[:300])
    kind = {429: "quota", 400: "bad_request", 401: "auth", 403: "auth", 404: "not_found"}.get(code)
    if kind is None:
        kind = "server" if code >= 500 else "bad_request"
    raise GeminiError(kind, f"Gemini HTTP {code} : {detail}")


# ====================================================================== validation
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF⭐⬆↔-↪⤴⤵]"
    "️?"
)


def limit_emojis(text: str, max_emojis: int = 1) -> str:
    count = 0

    def repl(m):
        nonlocal count
        count += 1
        return m.group(0) if count <= max_emojis else ""

    return re.sub(r"[ \t]{2,}", " ", EMOJI_RE.sub(repl, text)).strip()


def validate_output(raw: str, expected_category: str) -> dict:
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InvalidOutput(f"JSON invalide : {exc}") from exc
    if not isinstance(data, dict):
        raise InvalidOutput("Le JSON n'est pas un objet")
    for key in ("weather_summary", "advice", "category"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise InvalidOutput(f"Champ manquant ou vide : {key}")
    summary, advice = data["weather_summary"].strip(), data["advice"].strip()
    if len(advice) < 15:
        raise InvalidOutput("Conseil trop court")
    text = compose_text(summary, advice)
    lines = [l for l in text.splitlines() if l.strip()]
    if len(lines) > 5 or len(text) > 700:
        raise InvalidOutput(f"Message trop long ({len(lines)} lignes, {len(text)} caractères)")
    if data["category"].strip().lower() != expected_category.lower():
        log.info("Catégorie renvoyée '%s' remplacée par la catégorie imposée '%s'", data["category"], expected_category)
    return {"weather_summary": summary, "advice": advice, "category": expected_category, "text": text}


def compose_text(summary: str, advice: str) -> str:
    return limit_emojis(f"{summary}\n{advice}", 1)


# ====================================================================== résultat
@dataclass
class GenerationResult:
    text: str
    advice: str
    weather_summary: str
    category: str
    source: str  # ai | fallback
    model: str | None
    attempts: int
    similarity_max: float
    angle: str | None
    rejected: list[dict] = field(default_factory=list)  # doublons / JSON invalides écartés


# ====================================================================== fallback
FALLBACK_TEMPLATES = {
    "santé et bien-être": [
        "Avec {tmin} à {tmax} °C, offrez-vous 5 minutes d'étirements au réveil pour bien démarrer.",
        "Humidité à {humidity} % : aérez votre chambre 10 minutes ce matin pour un air plus sain.",
        "Profitez des {tmax} °C de l'après-midi pour une courte marche digestive après le déjeuner.",
        "Ce soir, coupez les écrans 30 minutes avant de dormir : votre sommeil vous dira merci.",
    ],
    "vêtements": [
        "Entre {tmin} et {tmax} °C, misez sur plusieurs couches faciles à retirer dans la journée.",
        "Vent jusqu'à {wind} km/h : une veste coupe-vent légère fera toute la différence.",
        "Matinée à {tmin} °C : un foulard léger dans le sac évitera le coup de froid du matin.",
        "Avec {tmax} °C au plus chaud, privilégiez des matières respirantes comme le coton ou le lin.",
    ],
    "activités extérieures": [
        "Avec {description} et {tmax} °C, c'est le moment idéal pour une balade en fin de journée.",
        "Vent à {wind} km/h : choisissez un parcours abrité pour votre sortie sportive.",
        "Programmez votre activité extérieure en milieu de journée, quand il fera {tmax} °C.",
        "Pourquoi ne pas déjeuner dehors aujourd'hui ? {description}, jusqu'à {tmax} °C.",
    ],
    "transport et déplacements": [
        "Prévoyez 10 minutes de marge pour vos trajets : {description} et vent à {wind} km/h.",
        "Avec {tmin} °C ce matin, laissez le pare-brise désembuer avant de partir.",
        "Et si vous faisiez un trajet à pied ou à vélo aujourd'hui ? Jusqu'à {tmax} °C annoncés.",
        "Vérifiez la pression de vos pneus : les écarts de température ({tmin}-{tmax} °C) la font varier.",
    ],
    "hydratation": [
        "Jusqu'à {tmax} °C aujourd'hui : gardez une gourde à portée de main et buvez par petites gorgées.",
        "Ajoutez quelques rondelles de citron ou de menthe à votre eau pour boire plus facilement.",
        "Mangez des fruits riches en eau (pastèque, orange, concombre) avec {tmax} °C annoncés.",
        "Fixez-vous un rappel toutes les deux heures pour boire un verre d'eau aujourd'hui.",
    ],
    "protection contre la pluie": [
        "Pluie probable à {rain_prob} % : glissez un parapluie compact dans votre sac.",
        "{rain_mm} mm attendus : privilégiez des chaussures imperméables aujourd'hui.",
        "Protégez votre téléphone et vos papiers dans une pochette étanche, la pluie est annoncée.",
        "Avec {rain_prob} % de risque d'averse, prévoyez un plan B à l'abri pour vos activités.",
    ],
    "protection solaire/UV": [
        "Indice UV de {uv} : appliquez une crème solaire avant de sortir, même en ville.",
        "UV à {uv} : lunettes de soleil et casquette sont vos alliées entre 12 h et 16 h.",
        "Cherchez l'ombre aux heures les plus chaudes, l'indice UV monte jusqu'à {uv}.",
        "Renouvelez la crème solaire toutes les 2 heures si vous restez dehors (UV {uv}).",
    ],
    "vie quotidienne": [
        "Avec {humidity} % d'humidité, c'est un bon jour pour étendre le linge {laundry}.",
        "Profitez de la lumière du jour pour ouvrir grand les rideaux et économiser l'électricité.",
        "Préparez dès ce soir vos affaires de demain pour une matinée plus sereine.",
        "Arrosez vos plantes tôt le matin ou en soirée pour limiter l'évaporation.",
    ],
}

FALLBACK_EMOJI = {"pluie": "☔", "orage": "⛈️", "neige": "❄️", "brouillard": "🌫️", "couvert": "☁️", "nuag": "⛅"}


def _emoji_for(weather: dict) -> str:
    desc = (weather.get("description") or "").lower()
    for key, emo in FALLBACK_EMOJI.items():
        if key in desc:
            return emo
    return "☀️"


def fallback_message(settings: Settings, weather: dict, category: str, previous: list[str],
                     attempts: int = 0, reason: str = "") -> GenerationResult:
    """Message construit par modèles de texte, avec les vraies données météo (aucune IA)."""
    values = {
        "tmin": weather.get("temp_min"), "tmax": weather.get("temp_max"),
        "humidity": weather.get("humidity"), "wind": weather.get("wind_kmh"),
        "rain_mm": weather.get("rain_mm"), "rain_prob": weather.get("rain_prob"),
        "uv": weather.get("uv_max") if weather.get("uv_max") is not None else "élevé",
        "description": weather.get("description", ""),
        "laundry": "à l'intérieur" if (weather.get("humidity") or 0) >= 75 else "dehors",
    }
    templates = [t.format(**values) for t in FALLBACK_TEMPLATES.get(category, FALLBACK_TEMPLATES["vie quotidienne"])]
    # Choix déterministe : le modèle le moins proche de l'historique ; à égalité, rotation selon le jour
    day_index = date.fromisoformat(weather["date"]).toordinal()
    scored = [(max_similarity(t, previous)[0], (i - day_index) % len(templates), t) for i, t in enumerate(templates)]
    score, _, advice = min(scored)
    uv = f", UV {weather['uv_max']}" if weather.get("uv_max") is not None else ""
    summary = (
        f"{_emoji_for(weather)} Bonjour ! À {settings.city_name} aujourd'hui : {weather.get('description')}, "
        f"de {weather.get('temp_min')} à {weather.get('temp_max')} °C, vent {weather.get('wind_kmh')} km/h, "
        f"pluie {weather.get('rain_prob')} % ({weather.get('rain_mm')} mm){uv}."
    )
    capitalized = advice[0].upper() + advice[1:]
    log.warning("Fallback modèles de texte utilisé (%s)", reason or "raison inconnue")
    return GenerationResult(
        text=compose_text(summary, f"Conseil du jour : {capitalized}"),
        advice=capitalized, weather_summary=summary, category=category, source="fallback",
        model=None, attempts=attempts, similarity_max=round(score, 4), angle=None,
    )


# ====================================================================== boucle principale
Transport = Callable[[Settings, str, str], str]


def generate_message(settings: Settings, weather: dict, category: str, recent: list[str], previous_365: list[str],
                     transport: Transport | None = None) -> GenerationResult:
    """Génère un message unique. transport(settings, system, user) -> texte brut (injectable pour les tests)."""
    transport = transport or call_gemini
    if not settings.gemini_api_key and transport is call_gemini:
        return fallback_message(settings, weather, category, previous_365, 0, "GEMINI_API_KEY absente")

    start_angle = date.fromisoformat(weather["date"]).toordinal() % len(ANGLES)
    too_close: str | None = None
    rejected: list[dict] = []
    retried_429 = False
    best_score = 0.0
    attempt = 0

    while attempt < settings.max_attempts:
        attempt += 1
        angle = ANGLES[(start_angle + attempt - 1) % len(ANGLES)]
        system, user = build_prompts(settings, weather, category, recent, angle, too_close)
        log.info("Essai %d/%d - angle « %s »", attempt, settings.max_attempts, angle)
        try:
            raw = transport(settings, system, user)
            out = validate_output(raw, category)
        except GeminiError as exc:
            if exc.kind == "quota" and not retried_429:
                retried_429 = True
                log.warning("Gemini 429 (quota) : attente %.0f s puis nouvel essai", settings.retry_wait_429)
                _sleep(settings.retry_wait_429)
                attempt -= 1  # le nouvel essai après 429 ne consomme pas un essai de régénération
                continue
            log.error("Gemini indisponible [%s] : %s", exc.kind, settings.mask(str(exc)))
            return fallback_message(settings, weather, category, previous_365, attempt, f"gemini:{exc.kind}")
        except InvalidOutput as exc:
            log.warning("Sortie invalide (essai %d) : %s -> régénération", attempt, exc)
            rejected.append({"attempt": attempt, "reason": "invalid_json", "detail": str(exc)})
            continue

        score, closest = max_similarity(out["advice"], previous_365)
        best_score = score
        log.info("Similarité max sur 365 j : %.3f (seuil %.2f)", score, settings.similarity_threshold)
        if score > settings.similarity_threshold:
            log.warning("Doublon détecté (%.3f) avec « %s » -> régénération", score, closest)
            rejected.append({"attempt": attempt, "reason": "duplicate", "score": score, "advice": out["advice"]})
            too_close = closest
            continue

        return GenerationResult(
            text=out["text"], advice=out["advice"], weather_summary=out["weather_summary"], category=category,
            source="ai", model=settings.gemini_model, attempts=attempt, similarity_max=round(score, 4),
            angle=angle, rejected=rejected,
        )

    res = fallback_message(settings, weather, category, previous_365, attempt,
                           f"{settings.max_attempts} essais sans résultat valide (dernier score {best_score:.3f})")
    res.rejected = rejected
    return res
