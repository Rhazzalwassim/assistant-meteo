import pytest
import requests

from meteo_assistant import sender as s
from tests.conftest import FakeResponse

TEXT = "Ciel dégagé à Casablanca.\nConseil : une veste légère."


def capture_post(monkeypatch, responses):
    calls = []
    responses = list(responses)

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json})
        r = responses.pop(0) if len(responses) > 1 else responses[0]
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(requests, "post", fake_post)
    return calls


def text_ok(group="PENDING"):
    return FakeResponse(200, {"to": "212600000000", "messageCount": 1, "messageId": "MSG-42",
                              "status": {"groupId": 1, "groupName": group, "name": f"{group}_ENROUTE"}})


def test_infobip_text_request(monkeypatch, settings):
    settings.channel = "whatsapp"
    calls = capture_post(monkeypatch, [text_ok()])
    res = s.send_message(settings, TEXT)
    c = calls[0]
    assert c["url"] == "https://abc123.api.infobip.com/whatsapp/1/message/text"
    assert c["headers"]["Authorization"] == f"App {settings.infobip_api_key}"
    assert c["headers"]["Content-Type"] == "application/json" and c["headers"]["Accept"] == "application/json"
    assert c["json"] == {"from": "447860099299", "to": "212600000000", "content": {"text": TEXT}}
    assert res.ok and res.provider_message_id == "MSG-42"


def test_infobip_template_request(monkeypatch, settings):
    settings.channel = "whatsapp"
    settings.infobip_template_name = "meteo_quotidienne"
    calls = capture_post(monkeypatch, [FakeResponse(200, {"messages": [
        {"to": "212600000000", "messageId": "TPL-1", "status": {"groupName": "PENDING"}}], "bulkId": "B"})])
    res = s.send_message(settings, TEXT)
    c = calls[0]
    assert c["url"].endswith("/whatsapp/1/message/template")
    m = c["json"]["messages"][0]
    assert m["from"] == "447860099299" and m["to"] == "212600000000"
    assert m["content"] == {"templateName": "meteo_quotidienne",
                            "templateData": {"body": {"placeholders": [TEXT]}}, "language": "fr"}
    assert res.ok and res.provider_message_id == "TPL-1"


def test_infobip_401_fails_without_retry(monkeypatch, settings):
    settings.channel = "whatsapp"
    calls = capture_post(monkeypatch, [FakeResponse(401, {"requestError": {"serviceException": {"text": "Invalid login"}}})])
    res = s.send_message(settings, TEXT)
    assert not res.ok and "401" in res.error and len(calls) == 1


def test_infobip_rejected_fails(monkeypatch, settings):
    settings.channel = "whatsapp"
    calls = capture_post(monkeypatch, [text_ok("REJECTED")])
    res = s.send_message(settings, TEXT)
    assert not res.ok and "REJECTED" in res.error and len(calls) == 1


def test_infobip_500_retried_three_times(monkeypatch, settings):
    settings.channel = "whatsapp"
    calls = capture_post(monkeypatch, [FakeResponse(500, {})])
    assert not s.send_message(settings, TEXT).ok and len(calls) == 3


def test_infobip_network_error_then_success(monkeypatch, settings):
    settings.channel = "whatsapp"
    calls = capture_post(monkeypatch, [requests.ConnectionError("down"), text_ok()])
    assert s.send_message(settings, TEXT).ok and len(calls) == 2


def test_telegram(monkeypatch, settings):
    settings.channel = "telegram"
    settings.telegram_bot_token = "123456:ABCdef"
    settings.telegram_chat_id = "999"
    calls = capture_post(monkeypatch, [FakeResponse(200, {"ok": True, "result": {"message_id": 7}})])
    res = s.send_message(settings, TEXT)
    assert calls[0]["url"] == "https://api.telegram.org/bot123456:ABCdef/sendMessage"
    assert calls[0]["json"] == {"chat_id": "999", "text": TEXT}
    assert res.ok and res.provider_message_id == "7"


def test_console(capsys, settings):
    assert s.send_message(settings, TEXT).ok
    assert "une veste légère" in capsys.readouterr().out


@pytest.mark.parametrize("channel,template,warn", [("whatsapp", "", True), ("whatsapp", "tpl", False),
                                                   ("telegram", "", False)])
def test_whatsapp_24h_warning(settings, channel, template, warn):
    settings.channel, settings.infobip_template_name = channel, template
    assert (s.whatsapp_window_warning(settings) is not None) == warn
