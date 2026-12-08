# Registre des credentials et des variables

> Ce registre décrit **quels** identifiants sont nécessaires, **où** les créer et **où** les mettre.
> Il ne contient **aucune valeur réelle**. Les valeurs vont dans `.env` (local, ignoré par git),
> dans les **Secrets GitHub** (production) ou dans les **Credentials n8n** (version n8n).

## 1. Credentials (secrets)

| # | Service | Variable | Type d'identifiant | Droits / portée requis | Où le créer | Obligatoire |
|---|---|---|---|---|---|---|
| 1 | Google Gemini | `GEMINI_API_KEY` | clé API (en-tête `x-goog-api-key`) | accès à l'API Generative Language (`generateContent`, `models.list`) sur un projet Google Cloud | <https://aistudio.google.com/apikey> | oui (sinon fallback texte) |
| 2 | OpenWeatherMap | `WEATHER_API_KEY` | clé API (paramètre `appid`) | offre gratuite : endpoint `/data/2.5/forecast` | <https://home.openweathermap.org/api_keys> | non (secours Open-Meteo) |
| 3 | Infobip | `INFOBIP_API_KEY` | clé API (en-tête `Authorization: App <clé>`) | portée **WhatsApp : envoi de messages** + lecture des expéditeurs (`/whatsapp/1/senders`) | <https://portal.infobip.com> → Developers → API Keys | oui si `CHANNEL=whatsapp` |
| 4 | Infobip | `INFOBIP_BASE_URL` | URL de base | `https://<sous-domaine>.api.infobip.com` ou `https://api.infobip.com` | page d'accueil du portail Infobip | oui si WhatsApp |
| 5 | Telegram | `TELEGRAM_BOT_TOKEN` | jeton de bot (`123456:ABC…`) | droit d'écrire aux utilisateurs qui ont démarré le bot | @BotFather → `/newbot` | oui si `CHANNEL` contient `telegram` |
| 5 bis | Discord | `DISCORD_WEBHOOK_URL` | URL de webhook (contient le jeton) | écrire dans **un seul salon** | salon → Modifier → Intégrations → Webhooks | oui si `CHANNEL` contient `discord` |
| 5 ter | Discord | `DISCORD_BOT_TOKEN` (+ `DISCORD_USER_ID`, non secret) | jeton de bot (en-tête `Authorization: Bot`) | permission **Send Messages** ; le bot doit partager un serveur avec le destinataire | Developer Portal → Application → Bot → Reset Token | pour recevoir en **message privé** |
| 6 | GitHub | (connexion `gh`) | jeton OAuth de GitHub CLI | portées `repo` + **`workflow`** (pousser `.github/workflows`) | `gh auth login --web --scopes workflow` | pour héberger sur GitHub |
| 7 | GitHub | (jeton dans cron-job.org) | *fine-grained personal access token* (en-tête `Authorization: Bearer`) | **un seul dépôt**, permission **Actions : Read and write** (déclencher `workflow_dispatch`) | <https://github.com/settings/personal-access-tokens/new> ; stocké uniquement dans cron-job.org | recommandé (envoi à l'heure exacte) |

Open-Meteo ne demande **aucun** identifiant.

## 2. Variables de configuration (non secrètes)

Ces valeurs sont **personnelles** (numéros de téléphone) mais ne sont pas des secrets d'accès. En production, on les place quand même dans les Secrets GitHub pour ne pas exposer les numéros.

| Variable | Exemple | Rôle | Où en production |
|---|---|---|---|
| `INFOBIP_WHATSAPP_SENDER` | `447860088970` | numéro expéditeur WhatsApp (chiffres, sans `+`) | Secret GitHub |
| `WHATSAPP_TO` | `2126XXXXXXXX` | numéro destinataire (indicatif pays, sans `+` ni `0`) | Secret GitHub |
| `TELEGRAM_CHAT_ID` | `123456789` | conversation Telegram (via `getUpdates`) | Secret GitHub |
| `CHANNEL` | `whatsapp` / `telegram` / `console` | canal d'envoi | `env:` de `daily.yml` |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | modèle (vérifier avec `scripts/list_gemini_models.py`) | `env:` de `daily.yml` |
| `INFOBIP_TEMPLATE_NAME` | vide | template WhatsApp approuvé (évite la fenêtre de 24 h) | `env:` |
| `INFOBIP_TEMPLATE_LANGUAGE` | `fr` | langue du template | `env:` |
| `CITY_NAME`, `LATITUDE`, `LONGITUDE` | `Rabat`, `34.0209`, `-6.8416` | lieu de la météo | `env:` |
| `TIMEZONE` | `Africa/Casablanca` | définit « aujourd'hui » | `env:` |
| `LANGUAGE` | `fr` | langue du message | `env:` |
| `SEND_HOUR`, `SEND_MINUTE` | `7`, `0` | heure d'envoi (mode `schedule` local uniquement ; sur GitHub, c'est cron-job.org à 11:00) | `.env` |
| `SIMILARITY_THRESHOLD` | `0.55` | seuil de doublon | `env:` |
| `MAX_ATTEMPTS` | `4` | essais de génération avant fallback | `env:` |
| `REQUIRE_APPROVAL` | `false` | validation humaine avant envoi | `env:` |
| `DB_PATH` | `meteo_history.db` | fichier SQLite | `env:` |

## 3. Créer les connexions sur une nouvelle machine : étapes

1. **Gemini.** Ouvrir AI Studio, cliquer sur *Create API key* et choisir un projet. Copier la clé dans `GEMINI_API_KEY`. Vérifier ensuite avec `python scripts/list_gemini_models.py` que `GEMINI_MODEL` est **DISPONIBLE**.
2. **OpenWeatherMap.** Créer un compte et confirmer l'e-mail, puis copier la clé de *API keys* dans `WEATHER_API_KEY`. ⚠️ L'activation peut prendre **jusqu'à 2 h** (erreur 401 en attendant).
3. **Infobip.**
   1. Dans le portail, relever la **Base URL** et créer une **API key** avec les droits WhatsApp.
   2. Dans *Channels and Numbers → WhatsApp*, noter le numéro expéditeur et son **mot-clé** de test.
   3. Depuis le téléphone destinataire, envoyer ce **mot-clé** sur WhatsApp au numéro expéditeur (enregistrement du numéro de test).
   4. Envoyer ensuite « ok » au moins **une fois toutes les 24 h** (règle WhatsApp pour les messages en texte libre).
4. **Telegram** (facultatif). Dans @BotFather, envoyer `/newbot` et récupérer le token. Écrire « bonjour » au bot, puis lire `chat.id` sur `https://api.telegram.org/bot<TOKEN>/getUpdates`.
5. **Tout vérifier.** Lancer `python scripts/check_keys.py`, qui doit afficher `OK` pour chaque service, puis `python scripts/check_keys.py --send-test` pour un vrai envoi de test.
6. **Production GitHub.**
   1. `gh auth login --web --scopes workflow`.
   2. `gh repo create assistant-meteo --private --source . --push`.
   3. Créer les secrets avec `gh secret set NOM` (la valeur est lue au clavier ou sur l'entrée standard et n'apparaît pas à l'écran), ou à la main dans *Settings → Secrets*.
7. **Version n8n.** Créer 3 credentials, que le workflow importé référence par leur nom :

   | Credential n8n | Type | Nom du champ | Valeur |
   |---|---|---|---|
   | `OpenWeatherMap appid` | Query Auth | `appid` | clé OWM |
   | `Gemini API key` | Header Auth | `x-goog-api-key` | clé Gemini |
   | `Infobip App key` | Header Auth | `Authorization` | `App <clé Infobip>` (avec le mot `App` et une espace) |

## 4. Règles de sécurité appliquées

- `.env` figure dans `.gitignore` et **n'a jamais été poussé**. `.env.example` ne contient que des valeurs fictives.
- Aucune clé dans le code, les tests, la documentation ou les logs. Un filtre de journalisation remplace toute clé par `***`, y compris dans les URL d'erreur.
- Les secrets sont envoyés à GitHub **par l'entrée standard**, sans jamais apparaître dans une ligne de commande.
- Une clé exposée (copiée dans un chat, une capture…) doit être **révoquée** et remplacée. La clé Infobip initiale a été remplacée pour cette raison.
- Moindre privilège : la clé Infobip n'a que les droits WhatsApp. Elle ne peut pas lire le solde du compte (403), ce qui est voulu.
