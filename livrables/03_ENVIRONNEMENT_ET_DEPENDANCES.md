# Environnement technique et dépendances

## 1. Environnement technique

### Production : là où l'automatisation tourne chaque jour

| Élément | Valeur |
|---|---|
| Hébergement | **GitHub Actions** (dépôt public `assistant-meteo`, secrets chiffrés), aucun serveur ni PC requis |
| Machine d'exécution | `ubuntu-latest` (machine virtuelle GitHub, recréée à chaque exécution) |
| Python | 3.11 (installé par `actions/setup-python@v5`) |
| Déclencheur | cron-job.org à 11:00 (seul déclencheur, appel `workflow_dispatch`). Le Maroc est en UTC+0 depuis le 20/09/2026 |
| Durée d'une exécution | environ 15 à 20 s (installation comprise) |
| Persistance | `meteo_history.db` (SQLite) commité dans le dépôt après chaque exécution |
| Secrets | GitHub → Settings → Secrets and variables → Actions (chiffrés, jamais affichés dans les logs) |
| Supervision | rapport « Step Summary » de chaque exécution, artefact `assistant.log` (30 jours), e-mail GitHub en cas d'échec |
| Coût | 0 € (quota gratuit GitHub Actions largement suffisant : environ 1 min/jour) |

### Développement : la machine sur laquelle le projet a été construit

| Élément | Version |
|---|---|
| Système | Windows 11 Pro (10.0.26300) |
| Python | 3.11.9 |
| Git | 2.56.0 |
| GitHub CLI (`gh`) | 2.106.1 (création du dépôt, envoi des secrets, suivi des exécutions) |
| Node.js | 23.9.0 (uniquement pour vérifier le code JavaScript du workflow n8n) |
| Éditeur | VS Code |
| Base de données | SQLite 3 (module `sqlite3` inclus dans Python, rien à installer) |

### Services externes (API)

| Service | Rôle | Offre utilisée |
|---|---|---|
| OpenWeatherMap | prévisions météo (source principale) | gratuite (60 appels/min) |
| Open-Meteo | secours météo + indice UV | gratuite, sans clé |
| Google Gemini (`gemini-3.5-flash-lite`) | rédaction du message | gratuite (Google AI Studio) |
| Infobip WhatsApp | envoi du message | compte d'essai, expéditeur de test partagé |
| Telegram Bot API | envoi du message (bot @meteo_rabat_bot) | gratuite |
| Discord (bot) | envoi du message en privé (webhook en secours) | gratuite |
| cron-job.org | déclenchement quotidien à 11:00 | gratuite |

## 2. Dépendances

### Bibliothèques Python (`requirements.txt`)

| Paquet | Version minimale | Version testée | Rôle |
|---|---|---|---|
| `requests` | 2.31 | 2.32.5 | appels HTTP (météo, Gemini, Infobip, Telegram, Discord) |
| `python-dotenv` | 1.0 | 1.2.2 | lecture du fichier `.env` |
| `APScheduler` | 3.10 (< 4) | 3.11.3 | planification locale (`schedule`), facultative en production GitHub |
| `tzdata` | **2026.3** | 2026.6 | fuseaux horaires ; ≥ 2026.3 est **obligatoire** (Maroc en UTC+0 depuis le 20/09/2026) |
| `pytest` | 8.0 | 9.2.0 | 85 tests automatisés |

Dépendances indirectes, installées automatiquement : `urllib3`, `certifi`, `idna`, `charset-normalizer` (via requests), `tzlocal` (via APScheduler).

### Bibliothèque standard Python utilisée (rien à installer)

`sqlite3` (historique), `json`, `re`, `unicodedata` (suppression des accents), `math` et `collections.Counter` (similarité), `zoneinfo` (fuseaux), `logging`, `argparse` (interface en ligne de commande), `dataclasses`.

Choix volontaire : **aucun SDK propriétaire**. Gemini et Infobip sont appelés en REST avec `requests`, ce qui rend le code lisible, portable et transposable dans n8n.

### Actions GitHub utilisées

| Action | Rôle |
|---|---|
| `actions/checkout@v4` | récupère le code et l'historique |
| `actions/setup-python@v5` | installe Python 3.11 (avec cache pip) |
| `actions/upload-artifact@v4` | conserve `assistant.log` pendant 30 jours |

## 3. Installation sur une nouvelle machine (résumé)

```bash
git clone https://github.com/<utilisateur>/assistant-meteo.git
cd assistant-meteo
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # Linux/macOS : cp .env.example .env ; À FAIRE UNE SEULE FOIS
python scripts/check_keys.py      # vérifie chaque clé sans l'afficher
pytest -v                         # 85 tests
python -m meteo_assistant.main run --dry-run
```

Le détail de chaque identifiant à créer est dans [04_REGISTRE_CREDENTIALS.md](04_REGISTRE_CREDENTIALS.md).
