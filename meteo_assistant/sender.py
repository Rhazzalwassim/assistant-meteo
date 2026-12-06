"""Envoi du message : WhatsApp (Infobip), Telegram ou console. 3 essais, journalisation."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import requests

from .config import Settings

log = logging.getLogger("meteo_assistant.sender")

MAX_SEND_TRIES = 3
BACKOFF_BASE = 2.0
_sleep = time.sleep  # remplaçable dans les tests

WHATSAPP_WINDOW_WARNING = (
    "ATTENTION WhatsApp : sans template (INFOBIP_TEMPLATE_NAME vide), un message en texte libre n'est livré que si "
    "le destinataire a écrit au numéro expéditeur dans les 24 dernières heures. Solutions : répondre « ok » chaque "
    "jour, utiliser un template approuvé, ou passer sur Telegram (CHANNEL=telegram)."
)


@dataclass
class SendResult:
    ok: bool
    channel: str
    provider_message_id: str | None = None
    error: str | None = None
    retryable: bool = True


def whatsapp_window_warning(settings: Settings) -> str | None:
    if settings.channel == "whatsapp" and not settings.infobip_template_name:
        return WHATSAPP_WINDOW_WARNING
    return None


# ---------------------------------------------------------------- Infobip (WhatsApp)
def infobip_request(settings: Settings, text: str) -> tuple[str, dict, dict]:
    """Construit (url, en-têtes, corps) de la requête Infobip — séparé pour être testable."""
    headers = {
        "Authorization": f"App {settings.infobip_api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if settings.infobip_template_name:
        url = f"{settings.infobip_base_url}/whatsapp/1/message/template"
        body = {
            "messages": [{
                "from": settings.infobip_whatsapp_sender,
                "to": settings.whatsapp_to,
                "content": {
                    "templateName": settings.infobip_template_name,
                    "templateData": {"body": {"placeholders": [text]}},
                    "language": settings.infobip_template_language,
                },
            }]
        }
    else:
        url = f"{settings.infobip_base_url}/whatsapp/1/message/text"
        body = {"from": settings.infobip_whatsapp_sender, "to": settings.whatsapp_to, "content": {"text": text}}
    return url, headers, body


def _send_infobip(settings: Settings, text: str) -> SendResult:
    url, headers, body = infobip_request(settings, text)
    resp = requests.post(url, headers=headers, json=body, timeout=settings.http_timeout)
    if resp.status_code != 200:
        retryable = resp.status_code == 429 or resp.status_code >= 500
        return SendResult(False, "whatsapp", error=f"Infobip HTTP {resp.status_code} : {settings.mask(resp.text[:300])}",
                          retryable=retryable)
    data = resp.json()
    msg = (data.get("messages") or [data])[0]  # template -> {"messages":[...]}, texte -> objet direct
    status = msg.get("status") or {}
    group = status.get("groupName", "")
    if group == "REJECTED":
        return SendResult(False, "whatsapp", msg.get("messageId"),
                          error=f"Infobip REJECTED : {status.get('name')} - {status.get('description')}", retryable=False)
    log.info("Infobip : message accepté (status=%s, messageId=%s)", group or "?", msg.get("messageId"))
    return SendResult(True, "whatsapp", msg.get("messageId"))


# ---------------------------------------------------------------- Telegram
def _send_telegram(settings: Settings, text: str) -> SendResult:
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    resp = requests.post(url, json={"chat_id": settings.telegram_chat_id, "text": text}, timeout=settings.http_timeout)
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code == 200 and data.get("ok"):
        return SendResult(True, "telegram", str(data["result"]["message_id"]))
    retryable = resp.status_code == 429 or resp.status_code >= 500
    return SendResult(False, "telegram", error=f"Telegram HTTP {resp.status_code} : {data.get('description', '')}",
                      retryable=retryable)


def _send_console(settings: Settings, text: str) -> SendResult:
    print("\n" + "=" * 60 + "\n" + text + "\n" + "=" * 60)
    return SendResult(True, "console", "console")


CHANNELS = {"whatsapp": _send_infobip, "telegram": _send_telegram, "console": _send_console}


def send_message(settings: Settings, text: str) -> SendResult:
    """Envoie avec 3 essais max (pas de nouvel essai sur une erreur définitive : 401, REJECTED...)."""
    fn = CHANNELS.get(settings.channel)
    if fn is None:
        return SendResult(False, settings.channel, error=f"CHANNEL inconnu : {settings.channel}", retryable=False)
    result = SendResult(False, settings.channel, error="non tenté")
    for attempt in range(1, MAX_SEND_TRIES + 1):
        try:
            result = fn(settings, text)
        except requests.RequestException as exc:
            result = SendResult(False, settings.channel, error=settings.mask(f"Erreur réseau : {exc}"))
        if result.ok:
            log.info("Envoi %s réussi (essai %d/%d)", settings.channel, attempt, MAX_SEND_TRIES)
            return result
        log.warning("Envoi %s échoué (essai %d/%d) : %s", settings.channel, attempt, MAX_SEND_TRIES,
                    settings.mask(result.error or ""))
        if not result.retryable:
            break
        if attempt < MAX_SEND_TRIES:
            _sleep(BACKOFF_BASE * attempt)
    log.error("Envoi %s définitivement échoué : %s", settings.channel, settings.mask(result.error or ""))
    return result
