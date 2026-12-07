"""Vérifie chaque clé du .env UNE fois et affiche OK/ERREUR — sans jamais afficher de clé.

    python scripts/check_keys.py
    python scripts/check_keys.py --send-test   # envoie aussi un vrai message de test sur le canal choisi

Gemini     : GET /v1beta/models (et vérifie que GEMINI_MODEL existe et supporte generateContent)
OWM        : un appel /data/2.5/forecast
Open-Meteo : un appel (secours, sans clé)
Infobip    : GET {BASE_URL}/whatsapp/1/senders (valide la clé « App ... » et l'expéditeur) ; aucun message envoyé
Telegram   : GET /getMe (si TELEGRAM_BOT_TOKEN est défini)
Discord    : GET <webhook> (lit le webhook sans rien publier)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meteo_assistant.config import load_settings  # noqa: E402

TIMEOUT = 15
RESULTS: list[tuple[str, bool, str]] = []


def report(name: str, ok: bool, detail: str, settings) -> None:
    detail = settings.mask(detail)
    RESULTS.append((name, ok, detail))
    print(f"[{'OK' if ok else 'ERREUR':^6}] {name:<12} {detail}")


def _err(resp) -> str:
    try:
        data = resp.json()
        msg = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else None
        msg = msg or data.get("message") or data.get("description")
        if not msg and "requestError" in data:
            msg = data["requestError"].get("serviceException", {}).get("text")
        return f"HTTP {resp.status_code} : {str(msg or resp.text)[:160]}"
    except ValueError:
        return f"HTTP {resp.status_code} : {resp.text[:160]}"


def check_gemini(s) -> None:
    if not s.gemini_api_key:
        return report("Gemini", False, "GEMINI_API_KEY vide", s)
    try:
        models, token = [], None
        while True:
            params = {"pageSize": 1000}
            if token:
                params["pageToken"] = token
            r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                             headers={"x-goog-api-key": s.gemini_api_key}, params=params, timeout=TIMEOUT)
            if r.status_code != 200:
                return report("Gemini", False, _err(r) + " -> clé invalide ou API non activée", s)
            data = r.json()
            models += data.get("models", [])
            token = data.get("nextPageToken")
            if not token:
                break
        gen = [m["name"].removeprefix("models/") for m in models
               if "generateContent" in m.get("supportedGenerationMethods", [])]
        if s.gemini_model in gen:
            report("Gemini", True, f"clé valide, modèle « {s.gemini_model} » disponible ({len(gen)} modèles)", s)
        else:
            close = [g for g in gen if "flash" in g][:6]
            report("Gemini", False, f"clé valide MAIS modèle « {s.gemini_model} » introuvable. "
                                    f"Exemples disponibles : {', '.join(close)}", s)
    except requests.RequestException as exc:
        report("Gemini", False, f"réseau : {exc}", s)


def check_owm(s) -> None:
    if not s.weather_api_key:
        return report("OpenWeather", False, "WEATHER_API_KEY vide (Open-Meteo sera utilisé)", s)
    try:
        r = requests.get("https://api.openweathermap.org/data/2.5/forecast",
                         params={"lat": s.latitude, "lon": s.longitude, "appid": s.weather_api_key,
                                 "units": "metric", "lang": "fr", "cnt": 1}, timeout=TIMEOUT)
        if r.status_code == 200:
            item = r.json()["list"][0]
            report("OpenWeather", True, f"{item['main']['temp']} °C, {item['weather'][0]['description']}", s)
        elif r.status_code == 401:
            report("OpenWeather", False, _err(r) + " -> clé invalide ou pas encore activée (jusqu'à 2 h)", s)
        else:
            report("OpenWeather", False, _err(r), s)
    except requests.RequestException as exc:
        report("OpenWeather", False, f"réseau : {exc}", s)


def check_open_meteo(s) -> None:
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast",
                         params={"latitude": s.latitude, "longitude": s.longitude, "daily": "uv_index_max",
                                 "forecast_days": 1, "timezone": s.timezone}, timeout=TIMEOUT)
        ok = r.status_code == 200
        report("Open-Meteo", ok, f"UV max {r.json()['daily']['uv_index_max'][0]}" if ok else _err(r), s)
    except requests.RequestException as exc:
        report("Open-Meteo", False, f"réseau : {exc}", s)


def check_infobip(s) -> None:
    problems = []
    if not s.infobip_base_url or "XXXXX" in s.infobip_base_url:
        problems.append("INFOBIP_BASE_URL non renseignée (contient XXXXX)")
    if not s.infobip_whatsapp_sender or not s.infobip_whatsapp_sender.isdigit():
        problems.append("INFOBIP_WHATSAPP_SENDER doit être un numéro (chiffres, sans +)")
    if not s.whatsapp_to or not s.whatsapp_to.isdigit():
        problems.append("WHATSAPP_TO doit être un numéro complet (chiffres, sans +), ex. 2126XXXXXXXX")
    if not s.infobip_api_key:
        problems.append("INFOBIP_API_KEY vide")
    if problems and ("XXXXX" in s.infobip_base_url or not s.infobip_base_url or not s.infobip_api_key):
        return report("Infobip", False, " ; ".join(problems), s)
    try:
        r = requests.get(f"{s.infobip_base_url}/whatsapp/1/senders",
                         headers={"Authorization": f"App {s.infobip_api_key}", "Accept": "application/json"},
                         timeout=TIMEOUT)
        if r.status_code == 200:
            senders = {x.get("sender"): x for x in r.json()}
            if s.infobip_whatsapp_sender not in senders:
                problems.append(f"expéditeur absent du compte (disponibles : {', '.join(senders) or 'aucun'})")
                msg = "clé valide"
            else:
                info = senders[s.infobip_whatsapp_sender]
                msg = f"clé valide, expéditeur {info.get('connectionStatus', '?')}"
                if info.get("testSender") and info.get("keywords"):
                    msg += f" (numéro de test : le destinataire doit d'abord envoyer « {info['keywords'][0]} »)"
            report("Infobip", not problems, msg + (" ; " + " ; ".join(problems) if problems else ""), s)
        else:
            report("Infobip", False, _err(r) + " -> vérifier la base URL et le format « App <clé> »", s)
    except requests.RequestException as exc:
        report("Infobip", False, f"réseau (base URL incorrecte ?) : {exc}", s)


def check_telegram(s) -> None:
    if not s.telegram_bot_token:
        if "telegram" in s.channels:
            report("Telegram", False, "TELEGRAM_BOT_TOKEN vide alors que CHANNEL=telegram", s)
        return
    try:
        r = requests.get(f"https://api.telegram.org/bot{s.telegram_bot_token}/getMe", timeout=TIMEOUT)
        data = r.json()
        ok = r.status_code == 200 and data.get("ok")
        detail = f"bot @{data['result']['username']}" if ok else _err(r)
        if ok and not s.telegram_chat_id:
            ok, detail = False, detail + " mais TELEGRAM_CHAT_ID vide"
        report("Telegram", bool(ok), detail, s)
    except (requests.RequestException, ValueError) as exc:
        report("Telegram", False, f"réseau : {exc}", s)


def check_discord(s) -> None:
    if s.discord_bot_token and s.discord_user_id:
        try:
            r = requests.get("https://discord.com/api/v10/users/@me",
                             headers={"Authorization": f"Bot {s.discord_bot_token}"}, timeout=TIMEOUT)
            ok = r.status_code == 200
            detail = (f"bot « {r.json().get('username')} », message privé à {len(s.discord_user_id.split(','))} "
                      "destinataire(s)") if ok else _err(r) + " -> token du bot invalide"
            return report("Discord", ok, detail, s)
        except (requests.RequestException, ValueError) as exc:
            return report("Discord", False, f"réseau : {exc}", s)
    if not s.discord_webhook_url:
        if "discord" in s.channels:
            report("Discord", False, "DISCORD_WEBHOOK_URL vide alors que CHANNEL contient discord", s)
        return
    try:
        r = requests.get(s.discord_webhook_url, timeout=TIMEOUT)
        ok = r.status_code == 200
        detail = f"webhook « {r.json().get('name')} »" if ok else _err(r) + " -> recopier l'URL du webhook"
        report("Discord", ok, detail, s)
    except (requests.RequestException, ValueError) as exc:
        report("Discord", False, f"réseau : {exc}", s)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--send-test", action="store_true", help="envoie un vrai message de test sur chaque canal de CHANNEL")
    args = ap.parse_args()
    s = load_settings()
    print(f"Vérification des clés (canal : {s.channel}) — aucune clé n'est affichée\n")
    check_gemini(s)
    check_owm(s)
    check_open_meteo(s)
    if "whatsapp" in s.channels or s.infobip_api_key:
        check_infobip(s)
    check_telegram(s)
    check_discord(s)
    if args.send_test:
        from meteo_assistant.sender import send_message

        res = send_message(s, "Test de l'assistant météo : si vous lisez ceci, l'envoi fonctionne.")
        report(f"Envoi {s.channel}", res.ok, res.provider_message_id or res.error or "", s)
    names = {"whatsapp": "Infobip", "telegram": "Telegram", "discord": "Discord"}
    required = {"Gemini", "OpenWeather", "Open-Meteo"} | {names[c] for c in s.channels if c in names}
    bad = [n for n, ok, _ in RESULTS if not ok and n in required]
    print("\nRésultat :", "toutes les clés nécessaires sont OK" if not bad else f"à corriger -> {', '.join(bad)}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
