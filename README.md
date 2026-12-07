# Assistant météo quotidien intelligent

Chaque jour à **10:00 (heure du Maroc)**, un message WhatsApp avec la météo de Rabat et **un conseil original**,
jamais répété pendant 365 jours. Le projet est hébergé sur **GitHub Actions** : aucun serveur, aucun PC allumé.

- Envoi : WhatsApp (Infobip), Telegram et/ou Discord, au choix ou tous à la fois (`CHANNEL=whatsapp,telegram,discord`)
- Météo : OpenWeatherMap (secours automatique : Open-Meteo, sans clé)
- Rédaction : Google Gemini (REST, sortie JSON imposée), **seule** étape qui utilise l'IA
- Catégorie, anti-doublons, stockage SQLite, envoi, planification : 100 % déterministes
- Version n8n équivalente : [`n8n/assistant_meteo_n8n.json`](n8n/assistant_meteo_n8n.json)

## Livrables

| Livrable | Fichier |
|---|---|
| Réponses du formulaire (structure du rapport) | [livrables/01_FORMULAIRE_REPONSES.md](livrables/01_FORMULAIRE_REPONSES.md) |
| Tutoriel pas à pas | [TUTORIAL.md](TUTORIAL.md) |
| Workflow n8n exporté en JSON | [n8n/assistant_meteo_n8n.json](n8n/assistant_meteo_n8n.json) · [guide d'import](n8n/README_n8n.md) |
| Prototype fonctionnel | ce dépôt (Python) + [workflow GitHub Actions](.github/workflows/daily.yml) |
| README : installation et utilisation | ce fichier |
| Environnement technique et dépendances | [livrables/03_ENVIRONNEMENT_ET_DEPENDANCES.md](livrables/03_ENVIRONNEMENT_ET_DEPENDANCES.md) |
| Schéma de l'architecture | [livrables/02_ARCHITECTURE.md](livrables/02_ARCHITECTURE.md) |
| Registre des credentials et variables | [livrables/04_REGISTRE_CREDENTIALS.md](livrables/04_REGISTRE_CREDENTIALS.md) |
| Test de transférabilité | [livrables/05_TEST_TRANSFERABILITE.md](livrables/05_TEST_TRANSFERABILITE.md) |
| Script de la vidéo de démonstration | [livrables/06_SCRIPT_VIDEO_DEMO.md](livrables/06_SCRIPT_VIDEO_DEMO.md) |

## Installation

Prérequis : Python 3.10+, Git, et des comptes Gemini, OpenWeatherMap, Infobip, Telegram et/ou Discord
(voir le [registre des credentials](livrables/04_REGISTRE_CREDENTIALS.md)).

```bash
git clone https://github.com/<utilisateur>/assistant-meteo.git
cd assistant-meteo
python -m venv .venv
# Windows : .venv\Scripts\activate    |    Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # UNE SEULE FOIS, puis remplissez vos clés (Windows : copy .env.example .env)
python scripts/check_keys.py  # vérifie chaque clé sans l'afficher
pytest -v                     # 85 tests, aucun appel réseau
python -m meteo_assistant.main run --dry-run
```

⚠️ Ne relancez jamais `copy .env.example .env` sur un projet déjà configuré : vos clés seraient écrasées.

## Utilisation

| Commande | Effet |
|---|---|
| `python -m meteo_assistant.main run` | cycle complet maintenant (météo → catégorie → IA → contrôle → envoi) |
| `python -m meteo_assistant.main run --dry-run` | génère et affiche, sans enregistrer ni envoyer |
| `python -m meteo_assistant.main run --dry-run --fake-weather` | idem avec une météo simulée |
| `python -m meteo_assistant.main schedule` | planificateur local (si on n'utilise pas GitHub Actions) |
| `python -m meteo_assistant.main approve` | envoie le message `pending` du jour (si `REQUIRE_APPROVAL=true`) |
| `python -m meteo_assistant.main history --days 30` | historique |
| `python -m meteo_assistant.main stats` | statistiques (catégories, taux de fallback, essais moyens) |
| `python scripts/simulate_year.py` | simulation de 365 jours (preuves chiffrées) |
| `python scripts/check_keys.py [--send-test]` | vérifie les clés (et envoie un message de test) |
| `python scripts/list_gemini_models.py` | modèles Gemini disponibles pour votre clé |
| `node n8n/test_n8n_nodes.js` | tests du code des nœuds n8n (10 scénarios) |

### En production (GitHub Actions)
- **cron-job.org** déclenche [`daily.yml`](.github/workflows/daily.yml) à **10:00 précises** (heure du Maroc) via l'API GitHub (voir `TUTORIAL.md` § 12 C).
- Secours : planification GitHub à 10:07, 10:37, 11:17 et 12:47 UTC (le Maroc est en UTC+0). Seule la première exécution réussie envoie le message.
- Test manuel : onglet **Actions → Message météo quotidien → Run workflow** (dry-run coché par défaut).
- Rapport de chaque exécution dans l'onglet Actions ; e-mail de GitHub en cas d'échec.
- Clés : *Settings → Secrets and variables → Actions*. Réglages (ville, canal, modèle) : bloc `env:` du workflow.

## Arborescence

```
meteo_assistant/   config · weather · categories · generator · similarity · storage · sender · main
tests/             85 tests pytest, tout simulé
scripts/           check_keys · simulate_year · list_gemini_models
n8n/               assistant_meteo_n8n.json (export) · src/*.js (code des nœuds) · build_workflow.py · test_n8n_nodes.js
livrables/         formulaire · architecture · environnement · credentials · transférabilité · script vidéo
.github/workflows/ daily.yml (envoi quotidien) · tests.yml (tests à chaque push)
meteo_history.db   historique SQLite (mis à jour par GitHub après chaque envoi)
```

> Sécurité : `.env` est ignoré par git. Aucune clé n'apparaît dans le code, les tests, la documentation, les logs ou le JSON n8n.
