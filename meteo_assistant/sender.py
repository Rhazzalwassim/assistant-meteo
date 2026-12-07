"""Envoi du message : WhatsApp (Infobip), Telegram, Discord ou console. 3 essais par canal, journalisation.

CHANNEL peut contenir plusieurs canaux séparés par des virgules (ex. « whatsapp,telegram,discord ») :
le message est envoyé sur chacun, et le résultat global n'est un succès que si tous ont réussi.
"""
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
    if "whatsapp" in settings.channels and not settings.infobip_template_name:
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


# ---------------------------------------------------------------- Discord
DISCORD_API = "https://discord.com/api/v10"


def _send_discord(settings: Settings, text: str) -> SendResult:
    """Message privé par le bot si DISCORD_BOT_TOKEN et DISCORD_USER_ID sont renseignés, sinon webhook de salon."""
    if settings.discord_bot_token and settings.discord_user_id:
        return _send_discord_dm(settings, text)
    return _send_discord_webhook(settings, text)


def _discord_fail(settings: Settings, resp, what: str) -> SendResult:
    retryable = resp.status_code == 429 or resp.status_code >= 500
    return SendResult(False, "discord", error=f"Discord {what} HTTP {resp.status_code} : {settings.mask(resp.text[:300])}",
                      retryable=retryable)


def _send_discord_dm(settings: Settings, text: str) -> SendResult:
    """Ouvre (ou retrouve) la conversation privée avec chaque destinataire, puis y publie le message.
    Le bot doit partager un serveur avec le destinataire."""
    headers = {"Authorization": f"Bot {settings.discord_bot_token}"}
    ids = []
    for uid in [u for u in settings.discord_user_id.split(",") if u]:
        resp = requests.post(f"{DISCORD_API}/users/@me/channels", headers=headers, json={"recipient_id": uid},
                             timeout=settings.http_timeout)
        if resp.status_code != 200:
            return _discord_fail(settings, resp, "ouverture MP")
        resp = requests.post(f"{DISCORD_API}/channels/{resp.json()['id']}/messages", headers=headers,
                             json={"content": text}, timeout=settings.http_timeout)
        if resp.status_code != 200:
            return _discord_fail(settings, resp, "MP")
        ids.append(str(resp.json().get("id")))
    return SendResult(True, "discord", ",".join(ids) or None)


def _send_discord_webhook(settings: Settings, text: str) -> SendResult:
    if not settings.discord_webhook_url:
        return SendResult(False, "discord", error="DISCORD_WEBHOOK_URL vide", retryable=False)
    resp = requests.post(settings.discord_webhook_url, params={"wait": "true"}, json={"content": text},
                         timeout=settings.http_timeout)
    if resp.status_code in (200, 204):
        try:
            msg_id = str(resp.json().get("id")) if resp.status_code == 200 else None
        except ValueError:
            msg_id = None
        return SendResult(True, "discord", msg_id)
    retryable = resp.status_code == 429 or resp.status_code >= 500
    return SendResult(False, "discord", error=f"Discord HTTP {resp.status_code} : {settings.mask(resp.text[:300])}",
                      retryable=retryable)


def _send_console(settings: Settings, text: str) -> SendResult:
    print("\n" + "=" * 60 + "\n" + text + "\n" + "=" * 60)
    return SendResult(True, "console", "console")


CHANNELS = {"whatsapp": _send_infobip, "telegram": _send_telegram, "discord": _send_discord,
            "console": _send_console}


def send_message(settings: Settings, text: str) -> SendResult:
    """Envoie sur chaque canal de CHANNEL. Résultat agrégé :
    ok = tous les canaux ont réussi ; channel = canaux réussis (« whatsapp,telegram ») ;
    provider_message_id = « canal:id » séparés par « ; » ; error = erreurs des canaux en échec."""
    channels = settings.channels
    if len(channels) == 1:
        res = _send_one(settings, channels[0], text)
        if not res.ok:  # channel = canaux réussis : aucun
            res = SendResult(False, "", res.provider_message_id, f"{channels[0]} : {res.error}", res.retryable)
        return res
    if not channels:
        return SendResult(False, "", error="CHANNEL vide", retryable=False)
    results = [_send_one(settings, c, text) for c in channels]
    ok_list = [r for r in results if r.ok]
    failed = [r for r in results if not r.ok]
    return SendResult(
        ok=not failed,
        channel=",".join(r.channel for r in ok_list),
        provider_message_id="; ".join(f"{r.channel}:{r.provider_message_id}" for r in ok_list) or None,
        error=" | ".join(f"{r.channel} : {r.error}" for r in failed) or None,
        retryable=any(r.retryable for r in failed),
    )


def _send_one(settings: Settings, channel: str, text: str) -> SendResult:
    """Un canal, 3 essais max (pas de nouvel essai sur une erreur définitive : 401, REJECTED...)."""
    fn = CHANNELS.get(channel)
    if fn is None:
        return SendResult(False, channel, error=f"CHANNEL inconnu : {channel}", retryable=False)
    result = SendResult(False, channel, error="non tenté")
    for attempt in range(1, MAX_SEND_TRIES + 1):
        try:
            result = fn(settings, text)
        except requests.RequestException as exc:
            result = SendResult(False, channel, error=settings.mask(f"Erreur réseau : {exc}"))
        if result.ok:
            log.info("Envoi %s réussi (essai %d/%d)", channel, attempt, MAX_SEND_TRIES)
            return result
        log.warning("Envoi %s échoué (essai %d/%d) : %s", channel, attempt, MAX_SEND_TRIES,
                    settings.mask(result.error or ""))
        if not result.retryable:
            break
        if attempt < MAX_SEND_TRIES:
            _sleep(BACKOFF_BASE * attempt)
    log.error("Envoi %s définitivement échoué : %s", channel, settings.mask(result.error or ""))
    return result
