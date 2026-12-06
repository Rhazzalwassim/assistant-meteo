import json

import pytest
import requests

from meteo_assistant import generator as g
from tests.conftest import FakeResponse

CAT = "vêtements"


def gemini_payload(advice, summary="Ciel dégagé à Casablanca, de 12 à 20 °C.", category=CAT, raw=None):
    text = raw if raw is not None else json.dumps(
        {"weather_summary": summary, "advice": advice, "category": category}, ensure_ascii=False)
    return {"candidates": [{"content": {"parts": [{"text": text}], "role": "model"}, "finishReason": "STOP"}]}


# ------------------------------------------------------------------ parsing / requête
def test_parse_normal_response():
    assert json.loads(g.parse_gemini_response(gemini_payload("Mettez un pull léger.")))["advice"] == "Mettez un pull léger."


def test_parse_blocked_response_without_candidates():
    with pytest.raises(g.GeminiError) as e:
        g.parse_gemini_response({"promptFeedback": {"blockReason": "SAFETY"}})
    assert e.value.kind == "blocked" and "SAFETY" in str(e.value)


def test_parse_candidate_without_parts():
    with pytest.raises(g.GeminiError) as e:
        g.parse_gemini_response({"candidates": [{"finishReason": "SAFETY"}]})
    assert e.value.kind == "blocked"


def test_request_format_and_key_in_header(monkeypatch, settings, weather):
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, body=json)
        return FakeResponse(200, gemini_payload("Une veste légère suffira pour la journée."))

    monkeypatch.setattr(requests, "post", fake_post)
    system, user = g.build_prompts(settings, weather, CAT, [], "astuce pratique")
    g.call_gemini(settings, system, user)
    assert seen["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
    assert settings.gemini_api_key not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == settings.gemini_api_key
    body = seen["body"]
    assert set(body) == {"systemInstruction", "contents", "generationConfig"}
    gc = body["generationConfig"]
    assert gc["responseMimeType"] == "application/json" and gc["responseSchema"]["required"]
    for banned in ("temperature", "topP", "top_p", "topK", "top_k"):
        assert banned not in gc
    assert "Casablanca" in body["contents"][0]["parts"][0]["text"]
    assert CAT in body["contents"][0]["parts"][0]["text"]


def test_prompt_contains_recent_and_avoid_block(settings, weather):
    _, user = g.build_prompts(settings, weather, CAT, ["vieux conseil A"], "mini-défi du jour", too_close="conseil X")
    assert "Date : dimanche 2026-12-06" in user
    assert "- vieux conseil A" in user and "« conseil X »" in user and "mini-défi du jour" in user


@pytest.mark.parametrize("code,kind", [(429, "quota"), (500, "server"), (503, "server"), (404, "not_found"),
                                       (403, "auth"), (400, "bad_request")])
def test_http_errors_mapped(monkeypatch, settings, code, kind):
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(code, {"error": {"message": "x"}}))
    with pytest.raises(g.GeminiError) as e:
        g.call_gemini(settings, "s", "u")
    assert e.value.kind == kind


def test_timeout_mapped(monkeypatch, settings):
    def boom(*a, **k):
        raise requests.Timeout()

    monkeypatch.setattr(requests, "post", boom)
    with pytest.raises(g.GeminiError) as e:
        g.call_gemini(settings, "s", "u")
    assert e.value.kind == "timeout"


# ------------------------------------------------------------------ validation
def test_validate_rejects_invalid_or_incomplete_json():
    with pytest.raises(g.InvalidOutput):
        g.validate_output("pas du json {", CAT)
    with pytest.raises(g.InvalidOutput):
        g.validate_output(json.dumps({"weather_summary": "x", "category": CAT}), CAT)
    with pytest.raises(g.InvalidOutput):
        g.validate_output(json.dumps({"weather_summary": "x", "advice": "", "category": CAT}), CAT)


def test_validate_limits_emojis_and_forces_category():
    out = g.validate_output(json.dumps({"weather_summary": "☀️ Beau temps 🌞", "advice": "Portez un chapeau 😎 en sortant.",
                                        "category": "autre"}), CAT)
    assert out["category"] == CAT
    assert len(g.EMOJI_RE.findall(out["text"])) == 1


# ------------------------------------------------------------------ boucle de génération
class FakeTransport:
    """Renvoie successivement les réponses fournies (str) ou lève les exceptions fournies."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.prompts = []

    def __call__(self, settings, system, user):
        self.prompts.append(user)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def J(advice):
    return json.dumps({"weather_summary": "Ciel dégagé, 12 à 20 °C.", "advice": advice, "category": CAT})


PREVIOUS = ["Pensez à prendre une veste légère car le vent souffle fort ce matin."]


def test_first_attempt_duplicate_second_accepted(settings, weather):
    t = FakeTransport(
        J("Pensez à prendre une veste légère, le vent souffle fort ce matin !"),
        J("Glissez une paire de gants fins dans votre poche pour le trajet du soir."),
    )
    res = g.generate_message(settings, weather, CAT, PREVIOUS, PREVIOUS, transport=t)
    assert res.source == "ai" and res.attempts == 2
    assert res.rejected[0]["reason"] == "duplicate"
    assert "gants" in res.advice
    # Le 2e prompt contient le conseil trop proche et un angle différent
    assert PREVIOUS[0] in t.prompts[1] and "ATTENTION" in t.prompts[1]
    assert t.prompts[0].split("Angle à adopter")[1][:40] != t.prompts[1].split("Angle à adopter")[1][:40]


def test_invalid_json_triggers_regeneration(settings, weather):
    t = FakeTransport("{oups", J("Optez pour un pull en laine fine, facile à retirer à midi."))
    res = g.generate_message(settings, weather, CAT, [], [], transport=t)
    assert res.source == "ai" and res.attempts == 2 and res.rejected[0]["reason"] == "invalid_json"


@pytest.mark.parametrize("kind", ["server", "timeout", "blocked", "not_found"])
def test_fallback_on_gemini_errors(settings, weather, kind):
    t = FakeTransport(g.GeminiError(kind, "x"))
    res = g.generate_message(settings, weather, CAT, [], [], transport=t)
    assert res.source == "fallback" and res.model is None
    assert "12.0" in res.text and "20.0" in res.text  # vraies données météo


def test_429_waits_then_retries_once_then_ok(monkeypatch, settings, weather):
    waits = []
    monkeypatch.setattr(g, "_sleep", waits.append)
    t = FakeTransport(g.GeminiError("quota", "429"), J("Superposez un t-shirt et une chemise ouverte aujourd'hui."))
    res = g.generate_message(settings, weather, CAT, [], [], transport=t)
    assert res.source == "ai" and res.attempts == 1 and len(waits) == 1


def test_429_twice_goes_to_fallback(settings, weather):
    t = FakeTransport(g.GeminiError("quota", "429"), g.GeminiError("quota", "429"))
    assert g.generate_message(settings, weather, CAT, [], [], transport=t).source == "fallback"


def test_500_via_real_http_path_goes_to_fallback(monkeypatch, settings, weather):
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(500, {"error": "boom"}))
    res = g.generate_message(settings, weather, CAT, [], [])
    assert res.source == "fallback"


def test_429_via_real_http_path(monkeypatch, settings, weather):
    calls = {"n": 0}

    def fake_post(*a, **k):
        calls["n"] += 1
        return FakeResponse(429, {"error": "quota"})

    monkeypatch.setattr(requests, "post", fake_post)
    res = g.generate_message(settings, weather, CAT, [], [])
    assert res.source == "fallback" and calls["n"] == 2  # 1 essai + 1 nouvel essai après attente


def test_all_attempts_duplicates_goes_to_fallback(settings, weather):
    dup = J(PREVIOUS[0])
    t = FakeTransport(*[dup] * settings.max_attempts)
    res = g.generate_message(settings, weather, CAT, PREVIOUS, PREVIOUS, transport=t)
    assert res.source == "fallback" and res.attempts == settings.max_attempts
    assert len(res.rejected) == settings.max_attempts


def test_fallback_picks_least_similar_template(settings, weather):
    first = g.fallback_message(settings, weather, CAT, [])
    second = g.fallback_message(settings, weather, CAT, [first.advice])
    assert first.advice != second.advice


def test_missing_key_uses_fallback(settings, weather):
    settings.gemini_api_key = ""
    assert g.generate_message(settings, weather, CAT, [], []).source == "fallback"
