"""Assemble le workflow n8n (JSON importable) à partir du code des nœuds (n8n/src/*.js).

    python n8n/build_workflow.py   ->   n8n/assistant_meteo_n8n.json
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"


def code(file: str) -> str:
    return (SRC / file).read_text(encoding="utf-8")


def node(name, type_, version, pos, params, **extra):
    n = {"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, "assistant-meteo/" + name)), "name": name, "type": type_,
         "typeVersion": version, "position": pos}
    n.update(extra)
    return n


def code_node(name, file, pos):
    return node(name, "n8n-nodes-base.code", 2, pos, {"jsCode": code(file)})


def http(name, pos, method, url, cred_type=None, cred_name=None, query=None, json_body=None, full=False):
    p = {"method": method, "url": url, "options": {"timeout": 20000}}
    if cred_type:
        p["authentication"] = "genericCredentialType"
        p["genericAuthType"] = cred_type
    if query:
        p["sendQuery"] = True
        p["queryParameters"] = {"parameters": [{"name": k, "value": v} for k, v in query.items()]}
    if json_body:
        p["sendBody"] = True
        p["specifyBody"] = "json"
        p["jsonBody"] = json_body
    if full:  # on récupère le code HTTP même en cas d'erreur (429, 500...) pour décider nous-mêmes
        p["options"]["response"] = {"response": {"fullResponse": True, "neverError": True}}
    extra = {}
    if cred_type:
        extra["credentials"] = {cred_type: {"id": "REMPLACER", "name": cred_name}}
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, p, **extra)


def if_node(name, pos, value):
    return node(name, "n8n-nodes-base.if", 2, pos, {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict"},
            "conditions": [{"id": f"cond-{value}", "leftValue": "={{ $json.decision }}", "rightValue": value,
                            "operator": {"type": "string", "operation": "equals"}}],
            "combinator": "and",
        },
        "options": {},
    })


nodes = [
    node("Chaque jour à 10:07", "n8n-nodes-base.scheduleTrigger", 1.2, [0, 300],
         {"rule": {"interval": [{"field": "cronExpression", "expression": "7 10 * * *"}]}}),
    code_node("Configuration et garde-fou", "01_configuration.js", [220, 300]),
    http("OpenWeatherMap (prévisions)", [440, 300], "GET", "https://api.openweathermap.org/data/2.5/forecast",
         "httpQueryAuth", "OpenWeatherMap appid",
         query={"lat": "={{ $json.cfg.lat }}", "lon": "={{ $json.cfg.lon }}", "units": "metric", "lang": "fr"}),
    http("Open-Meteo (UV et secours)", [660, 300], "GET", "https://api.open-meteo.com/v1/forecast",
         query={"latitude": "={{ $('Configuration et garde-fou').first().json.cfg.lat }}",
                "longitude": "={{ $('Configuration et garde-fou').first().json.cfg.lon }}",
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,"
                         "uv_index_max,wind_speed_10m_max,weather_code",
                "forecast_days": "1",
                "timezone": "={{ $('Configuration et garde-fou').first().json.cfg.timezone }}"}),
    code_node("Normaliser météo et catégorie", "02_meteo_categorie.js", [880, 300]),
    code_node("Préparer la requête Gemini", "03_prompt_gemini.js", [1100, 300]),
    http("Gemini generateContent", [1320, 300], "POST",
         "=https://generativelanguage.googleapis.com/v1beta/models/{{ $json.cfg.model }}:generateContent",
         "httpHeaderAuth", "Gemini API key", json_body="={{ JSON.stringify($json.geminiBody) }}", full=True),
    code_node("Valider le JSON et les doublons", "04_validation_doublons.js", [1540, 300]),
    if_node("Envoyer ?", [1760, 300], "send"),
    if_node("Régénérer ?", [1980, 460], "retry"),
    node("Attendre 5 s", "n8n-nodes-base.wait", 1.1, [2200, 620], {"resume": "timeInterval", "amount": 5, "unit": "seconds"}),
    code_node("Fallback (modèles de texte)", "05_fallback.js", [2200, 400]),
    code_node("Message final", "06_message_final.js", [2420, 200]),
    http("Infobip WhatsApp", [2640, 200], "POST", "={{ $json.cfg.infobipBaseUrl }}/whatsapp/1/message/text",
         "httpHeaderAuth", "Infobip App key", json_body="={{ JSON.stringify($json.infobipBody) }}", full=True),
    code_node("Enregistrer le statut d'envoi", "07_enregistrer.js", [2860, 200]),
]
# Les échecs réseau OWM ne doivent pas arrêter le workflow : Open-Meteo prend le relais
nodes[2]["onError"] = "continueRegularOutput"
nodes[3]["onError"] = "continueRegularOutput"


def link(*targets):
    return [[{"node": t, "type": "main", "index": 0} for t in group] for group in targets]


connections = {
    "Chaque jour à 10:07": {"main": link(["Configuration et garde-fou"])},
    "Configuration et garde-fou": {"main": link(["OpenWeatherMap (prévisions)"])},
    "OpenWeatherMap (prévisions)": {"main": link(["Open-Meteo (UV et secours)"])},
    "Open-Meteo (UV et secours)": {"main": link(["Normaliser météo et catégorie"])},
    "Normaliser météo et catégorie": {"main": link(["Préparer la requête Gemini"])},
    "Préparer la requête Gemini": {"main": link(["Gemini generateContent"])},
    "Gemini generateContent": {"main": link(["Valider le JSON et les doublons"])},
    "Valider le JSON et les doublons": {"main": link(["Envoyer ?"])},
    "Envoyer ?": {"main": link(["Message final"], ["Régénérer ?"])},            # vrai / faux
    "Régénérer ?": {"main": link(["Attendre 5 s"], ["Fallback (modèles de texte)"])},
    "Attendre 5 s": {"main": link(["Préparer la requête Gemini"])},             # boucle de régénération
    "Fallback (modèles de texte)": {"main": link(["Message final"])},
    "Message final": {"main": link(["Infobip WhatsApp"])},
    "Infobip WhatsApp": {"main": link(["Enregistrer le statut d'envoi"])},
}

workflow = {
    "name": "Assistant météo quotidien (Gemini + WhatsApp)",
    "nodes": nodes,
    "connections": connections,
    "active": False,
    "settings": {"executionOrder": "v1", "timezone": "Africa/Casablanca", "saveManualExecutions": True},
    "meta": {"templateCredsSetupCompleted": False},
    "pinData": {},
    "tags": [],
}

if __name__ == "__main__":
    out = HERE / "assistant_meteo_n8n.json"
    out.write_text(json.dumps(workflow, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{out.name} : {len(nodes)} nœuds, {sum(len(g) for c in connections.values() for g in c['main'])} liaisons")
