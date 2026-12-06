# Assistant météo quotidien intelligent

Chaque matin, un message météo + **un conseil original** (jamais répété pendant 365 jours) envoyé par
**WhatsApp (Infobip)**, **Telegram** ou dans la console.

- Météo : OpenWeatherMap (secours automatique : Open-Meteo, sans clé)
- Rédaction : Google Gemini (REST, sortie JSON imposée) — **seule** étape qui utilise l'IA
- Catégorie, anti-doublons, stockage SQLite, envoi, planification : 100 % déterministes

## Installation rapide

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate    |    Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # puis remplissez vos clés (Windows : copy .env.example .env)
python scripts/check_keys.py  # vérifie chaque clé sans l'afficher
pytest -v                     # 76 tests, aucun appel réseau
python -m meteo_assistant.main run --dry-run
```

## Commandes

| Commande | Effet |
|---|---|
| `python -m meteo_assistant.main run` | cycle complet maintenant (météo → catégorie → IA → contrôle → envoi) |
| `python -m meteo_assistant.main run --dry-run` | génère et affiche, sans enregistrer ni envoyer |
| `python -m meteo_assistant.main run --dry-run --fake-weather` | idem avec une météo simulée |
| `python -m meteo_assistant.main schedule` | envoi quotidien à `SEND_HOUR:SEND_MINUTE` (fuseau `TIMEZONE`) |
| `python -m meteo_assistant.main approve` | envoie le message `pending` du jour (si `REQUIRE_APPROVAL=true`) |
| `python -m meteo_assistant.main history --days 30` | historique |
| `python -m meteo_assistant.main stats` | statistiques (catégories, taux de fallback, essais moyens) |
| `python scripts/simulate_year.py` | simulation de 365 jours (preuves chiffrées) |
| `python scripts/list_gemini_models.py` | modèles Gemini disponibles pour votre clé |

## Arborescence

```
meteo_assistant/
  config.py      # lecture du .env, logs (clés masquées)
  weather.py     # OpenWeatherMap + secours Open-Meteo -> dict normalisé
  categories.py  # choix déterministe de la catégorie
  generator.py   # prompt + appel Gemini + validation + régénération + fallback
  similarity.py  # cosinus trigrammes + Jaccard mots
  storage.py     # SQLite
  sender.py      # Infobip WhatsApp | Telegram | console
  main.py        # orchestration + CLI
scripts/  check_keys.py  simulate_year.py  list_gemini_models.py
tests/    76 tests pytest, tout simulé
```

Le guide pas à pas complet se trouve dans [TUTORIAL.md](TUTORIAL.md).

> Sécurité : `.env` est ignoré par git. Aucune clé n'apparaît dans le code, les tests, la doc ou les logs.
