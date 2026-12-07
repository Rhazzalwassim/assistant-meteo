"""Discord (webhook) et envoi sur plusieurs canaux, avec reprise sans doublon."""
import requests

from meteo_assistant import sender as s
from meteo_assistant.config import mask_secrets
from meteo_assistant.sender import SendResult
from tests.conftest import FakeResponse
from tests.test_main import DAY, make

TEXT = "Ciel dégagé à Rabat.\nConseil : une veste légère."
WEBHOOK = "https://discord.com/api/webhooks/123456789/AbCdEf-secret_token"


def fake_post_by_host(monkeypatch, answers):
    """answers : {fragment d'URL : FakeResponse}. Enregistre chaque appel."""
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None, params=None):
        calls.append({"url": url, "json": json, "params": params})
        for frag, resp in answers.items():
            if frag in url:
                return resp
        raise AssertionError(f"URL inattendue : {url}")

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr(s, "_sleep", lambda *_: None)
    return calls


def test_channels_parsing(settings):
    settings.channel = "whatsapp, telegram,discord,telegram"
    assert settings.channels == ["whatsapp", "telegram", "discord"]


def test_discord_webhook_request(monkeypatch, settings):
    settings.channel = "discord"
    settings.discord_webhook_url = WEBHOOK
    calls = fake_post_by_host(monkeypatch, {"discord.com": FakeResponse(200, {"id": "D-1"})})
    res = s.send_message(settings, TEXT)
    assert calls[0]["url"] == WEBHOOK and calls[0]["json"] == {"content": TEXT}
    assert calls[0]["params"] == {"wait": "true"}
    assert res.ok and res.channel == "discord" and res.provider_message_id == "D-1"


def test_discord_404_no_retry(monkeypatch, settings):
    settings.channel = "discord"
    settings.discord_webhook_url = WEBHOOK
    calls = fake_post_by_host(monkeypatch, {"discord.com": FakeResponse(404, {"message": "Unknown Webhook"})})
    res = s.send_message(settings, TEXT)
    assert not res.ok and len(calls) == 1 and "404" in res.error


def test_discord_webhook_token_masked():
    assert "secret_token" not in mask_secrets(f"Erreur réseau : {WEBHOOK}", [])


def test_send_to_all_channels(monkeypatch, settings):
    settings.channel = "whatsapp,telegram,discord"
    settings.telegram_bot_token, settings.telegram_chat_id = "123:abc", "42"
    settings.discord_webhook_url = WEBHOOK
    calls = fake_post_by_host(monkeypatch, {
        "infobip": FakeResponse(200, {"messageId": "W-1", "status": {"groupName": "PENDING"}}),
        "telegram.org": FakeResponse(200, {"ok": True, "result": {"message_id": 7}}),
        "discord.com": FakeResponse(200, {"id": "D-1"}),
    })
    res = s.send_message(settings, TEXT)
    assert len(calls) == 3 and res.ok
    assert res.channel == "whatsapp,telegram,discord"
    assert res.provider_message_id == "whatsapp:W-1; telegram:7; discord:D-1"


def test_partial_failure_reports_successes(monkeypatch, settings):
    settings.channel = "telegram,discord"
    settings.telegram_bot_token, settings.telegram_chat_id = "123:abc", "42"
    settings.discord_webhook_url = WEBHOOK
    fake_post_by_host(monkeypatch, {
        "telegram.org": FakeResponse(200, {"ok": True, "result": {"message_id": 7}}),
        "discord.com": FakeResponse(401, {"message": "Invalid Webhook Token"}),
    })
    res = s.send_message(settings, TEXT)
    assert not res.ok and res.channel == "telegram" and res.error.startswith("discord")


class PerChannelSender:
    """Faux envoi : échoue sur les canaux listés dans `failing`."""

    def __init__(self, failing=()):
        self.failing, self.calls = set(failing), []

    def __call__(self, settings, text):
        chans = settings.channels
        self.calls.append(chans)
        ok = [c for c in chans if c not in self.failing]
        bad = [c for c in chans if c in self.failing]
        return SendResult(not bad, ",".join(ok), None, "; ".join(f"{c} : boom" for c in bad) or None)


def test_retry_only_missing_channels(settings, weather):
    settings.channel = "whatsapp,telegram,discord"
    sender = PerChannelSender(failing={"discord"})
    a = make(settings, weather, sender)
    res = a.run()
    assert res["status"] == "failed" and res["channels"] == "whatsapp,telegram"
    row = a.storage.get_by_date(DAY.isoformat())
    assert row["status"] == "failed" and row["channel"] == "whatsapp,telegram"

    sender.failing = set()  # Discord réparé : l'exécution suivante n'envoie qu'à Discord
    res = a.run()
    assert sender.calls[-1] == ["discord"]
    assert res["status"] == "sent" and a.storage.get_by_date(DAY.isoformat())["channel"] == "whatsapp,telegram,discord"
    assert a.run()["status"] == "already_sent" and len(sender.calls) == 2


def test_discord_dm_via_bot(monkeypatch, settings):
    settings.channel = "discord"
    settings.discord_webhook_url = WEBHOOK  # ignoré : le bot est prioritaire
    settings.discord_bot_token, settings.discord_user_id = "BOT.TOKEN.secret", "111"
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None, params=None):
        calls.append({"url": url, "headers": headers, "json": json})
        if url.endswith("/users/@me/channels"):
            return FakeResponse(200, {"id": "DM-9"})
        return FakeResponse(200, {"id": "M-5"})

    monkeypatch.setattr(requests, "post", fake_post)
    res = s.send_message(settings, TEXT)
    assert calls[0]["json"] == {"recipient_id": "111"}
    assert calls[0]["headers"]["Authorization"] == "Bot BOT.TOKEN.secret"
    assert calls[1]["url"].endswith("/channels/DM-9/messages") and calls[1]["json"] == {"content": TEXT}
    assert res.ok and res.provider_message_id == "M-5"


def test_discord_dm_403_no_retry(monkeypatch, settings):
    settings.channel = "discord"
    settings.discord_bot_token, settings.discord_user_id = "BOT.TOKEN.secret", "111"
    calls = fake_post_by_host(monkeypatch, {"discord.com": FakeResponse(403, {"message": "Cannot send messages to this user"})})
    res = s.send_message(settings, TEXT)
    assert not res.ok and len(calls) == 1 and "403" in res.error and "BOT.TOKEN" not in res.error
