# Tutoriel — Assistant météo quotidien intelligent

Ce guide permet de reproduire le projet **de zéro, sans aide**. Comptez environ 1 h (hors délai d'activation
des clés).

---

## 1. Problème

Chaque matin, on veut recevoir sur son téléphone un message court qui :

1. résume la météo du jour pour sa ville (températures, pluie, vent, UV) ;
2. donne **un conseil pratique et original**, adapté à la météo ;
3. ne répète **jamais** un conseil déjà donné au cours des **365 derniers jours** (ni mot pour mot, ni sous forme de paraphrase) ;
4. continue de fonctionner quand un service tombe (API météo, IA, messagerie).

Une IA générative rédige très bien, mais elle a tendance à se répéter et elle n'est pas fiable à 100 %.
Le projet n'utilise donc l'IA **que pour la rédaction**. Tout le reste est **déterministe**, donc testable :
choix de la catégorie, détection des doublons, stockage, envoi et planification.

## 2. Outils

| Besoin | Outil | Pourquoi |
|---|---|---|
| Langage | Python 3.10+ | simple, riche en bibliothèques |
| Météo (principale) | OpenWeatherMap `/data/2.5/forecast` | prévisions par créneaux de 3 h, gratuit |
| Météo (secours + UV) | Open-Meteo | gratuit, **sans clé**, fournit l'indice UV |
| Rédaction | Google Gemini (API REST, sans SDK) | sortie JSON imposée par `responseSchema` |
| Historique | SQLite (`sqlite3`, inclus dans Python) | aucun serveur à installer |
| WhatsApp | Infobip WhatsApp API | envoi de texte ou de template |
| Alternatives / en plus | Telegram Bot API, webhook Discord | gratuits, sans fenêtre de 24 h |
| Planification | APScheduler (`CronTrigger`) | envoi quotidien à heure fixe |
| Configuration | python-dotenv | clés dans `.env`, jamais dans le code |
| Tests | pytest | 85 tests, toutes les API simulées |

## 3. Prérequis

- Python **3.10 ou plus** (`python --version`)
- Un compte Google (pour Gemini), un compte OpenWeatherMap, un compte Infobip **ou** Telegram
- Un terminal et un éditeur de texte
- Le paquet `tzdata` **en version ≥ 2026.3** (déjà dans `requirements.txt`). Windows ne fournit pas de base des fuseaux horaires, et le Maroc est passé en UTC+0 permanent le 20 septembre 2026 : une base plus ancienne place Rabat en UTC+1, donc avec une heure d'avance

```bash
git clone <votre-depot> meteo && cd meteo      # ou copiez le dossier
python -m venv .venv
# Windows : .venv\Scripts\activate   |   Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                            # Windows : copy .env.example .env
```

## 4. Configuration

Toutes les valeurs se trouvent dans `.env` (jamais commité : il figure dans `.gitignore`).

| Variable | Exemple | Rôle |
|---|---|---|
| `GEMINI_API_KEY` | *(votre clé)* | clé Google AI Studio |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | modèle utilisé |
| `CHANNEL` | `whatsapp` / `telegram` / `discord` / `console`, ou plusieurs : `whatsapp,telegram,discord` | canal(aux) d'envoi |
| `INFOBIP_BASE_URL` | `https://abcd12.api.infobip.com` | URL **personnelle** de votre compte |
| `INFOBIP_API_KEY` | *(votre clé)* | clé API Infobip |
| `INFOBIP_WHATSAPP_SENDER` | `447860099299` | numéro expéditeur (chiffres, sans `+`) |
| `WHATSAPP_TO` | `212612345678` | destinataire (indicatif pays, sans `+` ni `0`) |
| `INFOBIP_TEMPLATE_NAME` | vide ou `meteo_quotidienne` | template approuvé (optionnel) |
| `INFOBIP_TEMPLATE_LANGUAGE` | `fr` | langue du template |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | | si `CHANNEL` contient `telegram` |
| `DISCORD_WEBHOOK_URL` | | Discord dans un salon (secret : l'URL contient le jeton) |
| `DISCORD_BOT_TOKEN`, `DISCORD_USER_ID` | | Discord en **message privé** (prioritaire sur le webhook) |
| `WEATHER_API_KEY` | *(votre clé)* | clé OpenWeatherMap |
| `CITY_NAME`, `LATITUDE`, `LONGITUDE` | `Casablanca`, `33.5731`, `-7.5898` | lieu |
| `TIMEZONE` | `Africa/Casablanca` | fuseau (définit « aujourd'hui » et l'heure d'envoi) |
| `LANGUAGE` | `fr` | langue du message rédigé par l'IA |
| `SEND_HOUR`, `SEND_MINUTE` | `7`, `0` | heure d'envoi |
| `SIMILARITY_THRESHOLD` | `0.55` | au-delà : conseil considéré comme doublon |
| `MAX_ATTEMPTS` | `4` | nombre maximal de générations avant le fallback |
| `REQUIRE_APPROVAL` | `false` | `true` = validation humaine avant envoi |
| `DB_PATH` | `meteo_history.db` | fichier SQLite |

### 4.1 Clé Gemini (gratuite)

1. Ouvrez <https://aistudio.google.com/apikey> et connectez-vous avec un compte Google.
2. Cliquez sur **Create API key** (ou « Créer une clé API »), puis choisissez ou créez un projet.
3. Copiez la clé dans `GEMINI_API_KEY=`.
4. **Vérifiez le nom du modèle** : les noms changent régulièrement.
   ```bash
   python scripts/list_gemini_models.py
   ```
   Le script liste les modèles qui acceptent `generateContent` et indique si `GEMINI_MODEL` est **DISPONIBLE**.
   Si ce n'est pas le cas, recopiez dans `.env` l'un des noms affichés (de préférence une variante `flash` ou `flash-lite`).

### 4.2 Clé OpenWeatherMap

1. Créez un compte sur <https://home.openweathermap.org/users/sign_up> et confirmez votre e-mail.
2. Récupérez la clé dans <https://home.openweathermap.org/api_keys> et placez-la dans `WEATHER_API_KEY=`.
3. **Attention** : une nouvelle clé peut mettre **jusqu'à 2 h** à s'activer. Pendant ce délai, l'API répond `401`.
   Le programme bascule alors automatiquement sur Open-Meteo.

### 4.3 Infobip (WhatsApp)

1. Créez un compte sur <https://portal.infobip.com> (un compte d'essai suffit).
2. Sur la page d'accueil du portail (ou dans **Developers → API Keys**), récupérez :
   - la **Base URL**, propre à votre compte, de la forme `https://xxxxxx.api.infobip.com` → `INFOBIP_BASE_URL` ;
   - une **API Key** → `INFOBIP_API_KEY`.
3. **Channels and Numbers → WhatsApp** : notez le numéro expéditeur. En compte d'essai, c'est un numéro
   de test partagé fourni par Infobip → `INFOBIP_WHATSAPP_SENDER` (chiffres uniquement).
4. `WHATSAPP_TO` : votre numéro au format international **sans `+`** (Maroc : `2126XXXXXXXX`).
   En compte d'essai, seul le numéro vérifié à l'inscription peut recevoir des messages.
5. **Fenêtre de 24 h** : WhatsApp ne livre un **texte libre** que si le destinataire a écrit au numéro
   expéditeur dans les dernières 24 h. Trois options :
   - envoyer « ok » chaque jour au numéro expéditeur ;
   - créer un **template** (Infobip → WhatsApp → Templates) dont le corps contient une variable `{{1}}`,
     attendre son approbation, puis renseigner `INFOBIP_TEMPLATE_NAME` (le message entier est passé dans `{{1}}`) ;
   - utiliser Telegram.

   Au démarrage, le programme affiche un avertissement si `CHANNEL=whatsapp` sans template.

### 4.4 Telegram (alternative simple)

1. Dans Telegram, ouvrez **@BotFather**, envoyez `/newbot`, choisissez un nom et un identifiant se terminant par `bot`.
2. BotFather renvoie un **token** → `TELEGRAM_BOT_TOKEN=`.
3. Envoyez un message quelconque (« bonjour ») à votre bot.
4. Ouvrez dans un navigateur `https://api.telegram.org/bot<TOKEN>/getUpdates` : relevez `"chat":{"id":123456789,...}` → `TELEGRAM_CHAT_ID=`.
5. Mettez `CHANNEL=telegram`, ou ajoutez-le aux autres canaux : `CHANNEL=whatsapp,telegram`.

### 4.4 bis Discord (webhook, sans bot)

1. Dans votre serveur Discord : clic droit sur le salon → **Modifier le salon → Intégrations → Webhooks → Nouveau webhook**.
2. Donnez-lui un nom (ex. « Météo Rabat »), puis **Copier l'URL du webhook** → `DISCORD_WEBHOOK_URL=`.
   Cette URL est un **secret** : quiconque la possède peut écrire dans le salon.
3. Ajoutez `discord` à `CHANNEL`, ex. `CHANNEL=whatsapp,telegram,discord`.

**Discord en message privé (au lieu du salon)** :
1. <https://discord.com/developers/applications> → **New Application** → onglet **Bot** → **Reset Token** → `DISCORD_BOT_TOKEN=`.
2. **OAuth2 → URL Generator** : cochez `bot`, puis la permission **Send Messages** ; ouvrez l'URL générée et ajoutez
   le bot à votre serveur (il doit partager un serveur avec chaque destinataire).
3. Discord → **Paramètres → Avancés → Mode développeur**, puis clic droit sur votre nom → **Copier l'identifiant de
   l'utilisateur** → `DISCORD_USER_ID=` (plusieurs identifiants possibles, séparés par des virgules).

**Plusieurs canaux** : le message est envoyé sur chacun. Si un canal échoue (ex. Discord indisponible), le statut du jour
reste `failed` et les exécutions suivantes (relance manuelle) ne renvoient le message **qu'aux canaux manquants** : jamais de doublon
sur un canal qui l'a déjà reçu.

### 4.5 Vérifier toutes les clés

```bash
python scripts/check_keys.py              # aucun message envoyé
python scripts/check_keys.py --send-test  # envoie en plus un vrai message de test
```

Chaque service est testé une fois et la clé n'est jamais affichée :

```
[  OK  ] Gemini       clé valide, modèle « gemini-3.5-flash-lite » disponible (49 modèles)
[  OK  ] OpenWeather  15.01 °C, partiellement nuageux
[  OK  ] Open-Meteo   UV max 3.8
[ERREUR] Infobip      INFOBIP_BASE_URL non renseignée (contient XXXXX) ; ...
```

## 5. Entrée

Le programme n'a besoin d'aucune saisie : ses entrées sont

1. la **configuration** `.env` (ville, coordonnées, fuseau, langue, canal) ;
2. la **météo du jour**, normalisée dans un dictionnaire unique, quelle que soit la source :

```json
{
  "date": "2026-12-06", "city": "Casablanca", "source": "openweathermap",
  "temp_current": 15.0, "temp_min": 12.0, "temp_max": 19.0,
  "humidity": 73, "wind_kmh": 14.3, "rain_mm": 2.3, "rain_prob": 54,
  "uv_max": 3.8, "description": "partiellement nuageux", "weather_code": null
}
```

3. l'**historique SQLite** : catégories des 30 derniers jours, 20 derniers conseils, conseils des 365 derniers jours.

Calculs OpenWeatherMap : on retient les créneaux de 3 h de la date locale (fuseau `TIMEZONE`).
min/max = extrêmes des créneaux ; actuelle = 1er créneau ; humidité = moyenne ; vent = max × 3,6 (m/s → km/h) ;
pluie = somme de `rain.3h` ; probabilité = max de `pop` × 100. OWM ne fournit pas l'UV : un appel Open-Meteo
léger le récupère, et si cet appel échoue, `uv_max = null` et la catégorie UV est désactivée.

## 6. Prompt(s)

Une seule requête est envoyée à `POST https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent`,
avec la clé dans l'en-tête `x-goog-api-key` (jamais dans l'URL). **Aucun** paramètre `temperature`, `top_p` ou `top_k`
n'est envoyé : ils sont dépréciés sur les modèles récents. La variété vient du prompt (angle, conseils à éviter).

### 6.1 `systemInstruction` (copie exacte, `{language}` = valeur de `LANGUAGE`)

```text
Tu es un assistant météo amical qui envoie chaque matin un court message à un particulier.
Règles impératives :
- Écris dans la langue suivante : {language}.
- Le message complet (weather_summary + advice) fait de 3 à 5 lignes au maximum.
- Utilise au maximum 1 emoji dans tout le message.
- weather_summary : 1 ou 2 phrases qui résument la météo du jour à partir des données fournies, sans inventer de chiffres.
- advice : 1 ou 2 phrases, un seul conseil concret, original et utile, strictement dans la catégorie imposée et adapté à la météo du jour.
- Le conseil ne doit ni reprendre ni paraphraser un conseil de la liste « à ne pas répéter ».
- category : recopie exactement la catégorie imposée.
- Réponds uniquement avec un objet JSON {"weather_summary": string, "advice": string, "category": string}.
```

### 6.2 `contents` (copie exacte du modèle ; les `{...}` sont remplacés par les données du jour)

```text
Ville : {city}
Date : {weekday} {date}
Données météo du jour :
- description : {description}
- température actuelle : {temp_current} °C (min {temp_min} °C, max {temp_max} °C)
- humidité : {humidity} %
- vent max : {wind_kmh} km/h
- pluie prévue : {rain_mm} mm (probabilité max {rain_prob} %)
- indice UV max : {uv}

Catégorie imposée pour le conseil : {category}
Angle à adopter pour le conseil : {angle}

Conseils récents à NE PAS répéter (ni reformuler) :
{recent}{avoid_block}
```

Bloc ajouté **uniquement lors d'une régénération pour cause de doublon** (`{avoid_block}` ci-dessus) :

```text
ATTENTION : ta proposition précédente était trop proche de ce conseil déjà envoyé :
« {too_close} »
Propose une idée réellement différente (autre action, autre moment de la journée, autre objet), avec l'angle « {angle} ».
```

`{angle}` est pris, dans l'ordre, dans la liste suivante (le point de départ dépend de la date ; chaque régénération passe à l'angle suivant) :

1. astuce pratique
2. fait surprenant
3. question au lecteur
4. mini-défi du jour
5. conseil pour le soir
6. idée pour le trajet
7. geste malin et économique
8. conseil express en une minute

### 6.3 `generationConfig`

```json
{
  "systemInstruction": {
    "parts": [
      {
        "text": "<systemInstruction>"
      }
    ]
  },
  "contents": [
    {
      "role": "user",
      "parts": [
        {
          "text": "<contents>"
        }
      ]
    }
  ],
  "generationConfig": {
    "responseMimeType": "application/json",
    "responseSchema": {
      "type": "OBJECT",
      "properties": {
        "weather_summary": {
          "type": "STRING"
        },
        "advice": {
          "type": "STRING"
        },
        "category": {
          "type": "STRING"
        }
      },
      "required": [
        "weather_summary",
        "advice",
        "category"
      ],
      "propertyOrdering": [
        "weather_summary",
        "advice",
        "category"
      ]
    }
  }
}
```

Réponse attendue : `candidates[0].content.parts[0].text` contient par exemple
`{"weather_summary": "...", "advice": "...", "category": "santé et bien-être"}`.

## 7. Workflow

```mermaid
flowchart TD
    A(["Déclenchement : cron-job.org 11:00 → GitHub Actions<br/>ou commande run"]) --> B{Message du jour<br/>déjà 'sent' ?}
    B -- oui --> Z([Ne rien faire])
    B -- non --> C[Météo OpenWeatherMap<br/>3 essais + backoff]
    C -- échec 401/429/5xx/timeout --> C2[Secours Open-Meteo]
    C --> D
    C2 --> D[Dict météo normalisé]
    D --> E[Catégorie déterministe<br/>filtres pluie/UV/chaleur<br/>moins utilisée sur 30 j, ≠ veille]
    E --> F[Prompt : météo + catégorie + angle<br/>+ 20 derniers conseils]
    F --> G[Appel Gemini REST<br/>JSON imposé]
    G -- 429 --> G1[Attente puis 1 nouvel essai] --> G
    G -- 500/503/timeout/bloqué --> K[Fallback modèles de texte]
    G --> H{JSON valide ?}
    H -- non --> F
    H -- oui --> I{Similarité > seuil<br/>avec 365 j ?}
    I -- oui, essais < MAX --> F2[Ajout du conseil trop proche<br/>+ nouvel angle] --> G
    I -- oui, essais = MAX --> K
    I -- non --> J[Message validé]
    K --> J
    J --> L[(SQLite : status pending)]
    L --> M{REQUIRE_APPROVAL ?}
    M -- oui --> N([Affichage, attente de 'approve'])
    N --> O
    M -- non --> O[Envoi WhatsApp / Telegram / Discord<br/>3 essais par canal]
    O -- succès --> P[(status = sent + messageId)]
    O -- échec --> Q[(status = failed)]
```

## 8. Étapes d'implémentation

Codez dans cet ordre et lancez `pytest` après chaque module : tout doit passer avant de continuer.

1. **`config.py`** : charge `.env` avec `load_dotenv`, construit un objet `Settings` (dataclass) et configure les logs
   dans `logs/assistant.log` avec un `logging.Filter` qui remplace toute clé connue par `***` (y compris dans les URL,
   par exemple `appid=...`).
2. **`weather.py`**
   - `_get_json()` : 3 essais, backoff 1 s puis 2 s ; pas de nouvel essai sur 401/403/404.
   - `parse_openweathermap()` : filtre les créneaux du jour local et les agrège (voir § 5).
   - `parse_open_meteo()` : lit `current` et `daily[0]`, puis traduit le code WMO en français (table `WMO_CODES_FR`).
   - `get_weather()` : essaie OWM puis Open-Meteo, et lève `WeatherError` si les deux échouent.
   - `simulated_weather()` : météo aléatoire réaliste (tests, `--fake-weather`, simulation).
3. **`categories.py`** : 8 catégories. `valid_categories()` applique les filtres (pluie ≥ 40 % ou ≥ 1 mm ; UV connu et ≥ 5).
   `choose_category()` retire la catégorie de la veille, impose « hydratation » si la max ≥ 28 °C, puis prend
   `min(candidats, key=(nb d'utilisations sur 30 j, date de dernière utilisation, ordre de la liste))`.
   Le résultat est **entièrement déterministe**.
4. **`similarity.py`** : `normalize()` (minuscules, suppression des accents via `unicodedata`, de la ponctuation et
   des mots vides), puis `score = 0,5 × cosinus(trigrammes de caractères) + 0,5 × Jaccard(mots)`.
   Score > `SIMILARITY_THRESHOLD` ⇒ doublon.
5. **`storage.py`** : table `messages` (voir ci-dessous), contrainte `UNIQUE(date)`. Un message `sent` ne peut pas être écrasé.
   ```sql
   id, date UNIQUE, city, category, weather_json, weather_source, text, advice, similarity_max,
   attempts, source ('ai'|'fallback'), model, channel, provider_message_id,
   status ('pending'|'approved'|'sent'|'failed'), created_at, sent_at
   ```
6. **`generator.py`**
   - `build_prompts()`, `build_request_body()` (voir § 6), `call_gemini()` : traduit les codes HTTP en
     `GeminiError(kind)` (`quota`, `server`, `auth`, `not_found`, `timeout`, `blocked`...).
   - `parse_gemini_response()` : sans `candidates` ou sans `parts`, la réponse est considérée comme bloquée.
   - `validate_output()` : `json.loads`, présence des 3 champs non vides, au plus 5 lignes et 1 emoji ;
     sinon `InvalidOutput` ⇒ régénération.
   - `generate_message()` : boucle de `MAX_ATTEMPTS` essais. Sur un doublon, le conseil trop proche est ajouté
     au prompt et l'angle change. Sur un 429 : attente puis un seul nouvel essai. Sur toute autre erreur Gemini,
     ou une fois les essais épuisés : `fallback_message()`.
   - `fallback_message()` : 4 modèles de texte par catégorie, remplis avec les vraies données. On choisit celui
     qui ressemble le moins à l'historique, et le message est enregistré avec `source='fallback'`.
7. **`sender.py`** : Infobip (`/whatsapp/1/message/text` ou `/message/template`, en-tête `Authorization: App <clé>`),
   Telegram (`sendMessage`), Discord (webhook), console ; plusieurs canaux possibles. 3 essais, sans nouvel essai sur une erreur définitive (401, `REJECTED`).
8. **`main.py`** : la classe `Assistant` orchestre un cycle (`run`, `approve`). La CLI `argparse` expose
   `run [--dry-run] [--fake-weather] | schedule | approve | history --days N | stats`.
   `schedule` utilise `BlockingScheduler` + `CronTrigger(hour, minute, timezone)` avec `misfire_grace_time=3 h`
   et `coalesce=True`, plus un rattrapage au démarrage si l'heure d'envoi est passée sans message envoyé.
9. **Scripts** : `check_keys.py`, `list_gemini_models.py`, `simulate_year.py`.

Lancer les tests :

```bash
pytest -v
```

Les tests simulent toutes les API (un fixture `autouse` fait échouer tout appel réseau réel). Ils couvrent : le parsing
OWM et Open-Meteo, la bascule OWM → Open-Meteo, les réponses Gemini (normale, bloquée, JSON invalide, 429, 500), les
catégories, la similarité (doublon exact, paraphrase, conseil différent), la régénération, les requêtes Infobip
(URL, en-tête, corps, template, PENDING/REJECTED/401), l'absence de double envoi, le mode approbation et l'absence de clés dans les logs.

## 9. Sortie

Exemple réel obtenu avec `run --dry-run` (Casablanca, 6 décembre 2026) :

```
Bonjour ! Le ciel à Casablanca est partiellement nuageux aujourd'hui, avec une température de 15 °C et de légères averses prévues.
Pour votre soirée, préparez une infusion de thym chaud avec un peu de miel pour apaiser vos voies respiratoires face à l'humidité ambiante ☕
------------------------------------------------------------
Météo (openweathermap) : partiellement nuageux, 12.0–19.0 °C, pluie 54 % / 2.3 mm, UV 3.8
Catégorie : santé et bien-être | angle : conseil pour le soir | source : ai | essais : 1 | similarité max : 0.000
```

Exemple de message de **fallback** (Gemini indisponible) :

```
☔ Bonjour ! À Casablanca aujourd'hui : pluie faible, de 11.2 à 19.4 °C, vent 24.1 km/h, pluie 65 % (2.5 mm), UV 3.4.
Conseil du jour : Pluie probable à 65 % : glissez un parapluie compact dans votre sac.
```

Extrait de `logs/assistant.log` :

```
2026-12-06 22:54:02 | INFO | meteo_assistant.main | Catégorie choisie : santé et bien-être (moins utilisée sur 30 j (0 fois), veille=aucune)
2026-12-06 22:54:02 | INFO | meteo_assistant.generator | Essai 1/4 - angle « conseil pour le soir »
2026-12-06 22:54:04 | INFO | meteo_assistant.generator | Similarité max sur 365 j : 0.000 (seuil 0.55)
2026-12-06 22:54:04 | INFO | meteo_assistant.main | Dry-run : ni enregistrement ni envoi (durée 3.45 s)
```

Preuves chiffrées : `python scripts/simulate_year.py` simule 365 jours avec un faux LLM qui recopie volontairement
d'anciens conseils (35 % des cas), produit parfois du JSON invalide et tombe parfois en panne. Le script affiche
le nombre de doublons bloqués, la répartition des catégories, le taux de fallback et le nombre de doublons restants
(qui doit être 0). Le taux de fallback dépend directement du taux de recopie simulé : essayez `--reuse-rate 0.1`.

## 10. Erreurs courantes

| Symptôme | Cause | Solution |
|---|---|---|
| OWM `401 Invalid API key` | clé neuve pas encore activée (jusqu'à 2 h) ou mal copiée | patienter ; en attendant, Open-Meteo prend le relais automatiquement |
| Gemini `404 models/... is not found` | nom de modèle inexistant ou retiré | `python scripts/list_gemini_models.py`, puis corriger `GEMINI_MODEL` |
| Gemini `429 RESOURCE_EXHAUSTED` | quota gratuit dépassé (requêtes/minute ou /jour) | le programme attend puis réessaie une fois, sinon passe au fallback ; réessayer plus tard ou choisir un modèle `flash-lite` |
| Gemini `400 API key not valid` / `403 PERMISSION_DENIED` | clé invalide, révoquée ou API non activée sur le projet | recréer une clé sur AI Studio |
| Gemini : réponse sans `candidates` (`blockReason: SAFETY`) | filtres de sécurité | fallback automatique ; vérifier que le prompt n'a pas été modifié |
| Infobip `401 Unauthorized` | en-tête mal formé | il faut exactement `Authorization: App <clé>` (le mot `App`, une espace, puis la clé) et la bonne `INFOBIP_BASE_URL` |
| Infobip `200` mais message jamais reçu | fenêtre WhatsApp de 24 h fermée | écrire « ok » au numéro expéditeur, utiliser un template, ou passer sur Telegram |
| Infobip `REJECTED` | numéro destinataire non autorisé (compte d'essai) ou mal formé | numéro vérifié, format `2126XXXXXXXX` sans `+` |
| `ZoneInfoNotFoundError` (Windows) | base des fuseaux absente | `pip install tzdata` |
| Mauvais jour ou décalage d'une heure autour de minuit | base des fuseaux périmée (Maroc en UTC+0 depuis le 20/09/2026) | `pip install -U tzdata` (≥ 2026.3) |
| Caractères illisibles dans la console Windows | encodage | le programme force l'UTF-8 ; sinon `chcp 65001` |

## 11. Dépannage

1. **Lire les logs** : `logs/assistant.log` retrace chaque étape (source météo, catégorie, angle, score, essais, source IA, statut d'envoi, durée).
2. **Isoler les clés** : `python scripts/check_keys.py`.
3. **Tester sans rien envoyer** : `python -m meteo_assistant.main run --dry-run` (ajoutez `--fake-weather` pour exclure l'API météo).
4. **Tester le canal seul** : mettez `CHANNEL=console`, ou utilisez `python scripts/check_keys.py --send-test`.
5. **« Déjà envoyé aujourd'hui »** : c'est voulu (un seul envoi par jour). Pour un nouvel essai en développement, utilisez une autre base (`DB_PATH=dev.db`).
6. **Message en `failed`** : relancez simplement `run` ; le même message validé est renvoyé, sans nouvelle génération.
7. **Consulter la base** : `python -m meteo_assistant.main history --days 7` ou `sqlite3 meteo_history.db "select date,status,source,category from messages"`.
8. **Trop de fallbacks** : la commande `stats` affiche le taux. Si les doublons sont fréquents, le seuil 0,55 est peut-être trop bas pour votre usage (essayez 0,6).

## 12. Hébergement permanent

L'ordinateur doit être allumé à l'heure d'envoi. Deux approches :

**A. Processus permanent (`schedule`)**, avec un service systemd sur un VPS Linux (Ubuntu) :

```ini
# /etc/systemd/system/meteo.service
[Unit]
Description=Assistant météo quotidien
After=network-online.target

[Service]
WorkingDirectory=/home/ubuntu/meteo
ExecStart=/home/ubuntu/meteo/.venv/bin/python -m meteo_assistant.main schedule
Restart=always
User=ubuntu

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now meteo
journalctl -u meteo -f        # suivre l'exécution
```

**B. Exécution ponctuelle par cron** (plus léger : rien ne tourne entre deux envois) :

```cron
# crontab -e   (le serveur doit être à l'heure locale, ou adaptez l'heure)
0 7 * * * cd /home/ubuntu/meteo && .venv/bin/python -m meteo_assistant.main run >> logs/cron.log 2>&1
```

Comme `run` n'envoie jamais deux fois le même jour, une exécution supplémentaire (par exemple à 9 h pour rattraper
une panne) est sans risque.

**Windows** : Planificateur de tâches → Créer une tâche de base → Quotidienne à 07:00 → Programme :
`C:\chemin\meteo\.venv\Scripts\python.exe`, arguments : `-m meteo_assistant.main run`, dossier de départ : `C:\chemin\meteo`.

Un petit VPS (1 vCPU, 512 Mo) suffit largement. Copiez le `.env` sur le serveur par `scp`, **jamais** par git.

### C. GitHub Actions : hébergement gratuit, sans serveur ni PC allumé (solution retenue)

GitHub exécute le workflow `.github/workflows/daily.yml` chaque jour, sur ses propres machines :

- **11:07, 11:37, 12:17 et 12:47 UTC** (même heure au Maroc, en UTC+0 depuis le 20 septembre 2026) : cycle complet
  `python -m meteo_assistant.main run`. GitHub peut **retarder ou sauter** une exécution planifiée, surtout à l'heure
  pile : plusieurs déclenchements à des minutes décalées servent de filet de sécurité. Seul le premier qui réussit
  envoie le message ; les suivants constatent « déjà envoyé » et ne font rien (et retentent l'envoi s'il est `failed`) ;
- après chaque exécution, `meteo_history.db` est **commité dans le dépôt**. L'historique (anti-doublons sur 365 jours,
  un seul envoi par jour, rotation des catégories) est ainsi conservé d'un jour à l'autre ;
- le journal `logs/assistant.log` est disponible pendant 30 jours dans l'onglet **Actions → exécution → Artifacts**.

Un second workflow, `tests.yml`, lance `pytest -v` à chaque push.

**Mise en place :**

1. Créez un dépôt **privé** sur <https://github.com/new>, sans README (le dépôt doit être vide).
2. Poussez le projet. Le fichier `.env` n'est **jamais** poussé : il figure dans `.gitignore`.
   ```bash
   git remote add origin https://github.com/<utilisateur>/<depot>.git
   git push -u origin main
   ```
3. Dans le dépôt : **Settings → Secrets and variables → Actions → New repository secret**. Créez un secret par ligne,
   avec la valeur copiée depuis votre `.env` :
   `GEMINI_API_KEY`, `WEATHER_API_KEY`, `INFOBIP_API_KEY`, `INFOBIP_BASE_URL`, `INFOBIP_WHATSAPP_SENDER`, `WHATSAPP_TO`
   (et `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL` ou `DISCORD_BOT_TOKEN` + `DISCORD_USER_ID` si vous utilisez Telegram ou Discord).
4. Les réglages non secrets (ville, coordonnées, canal, modèle) se trouvent dans le bloc `env:` de `daily.yml` :
   modifiez-les à cet endroit.
5. Test : **Actions → Message météo quotidien → Run workflow**. Une exécution verte affiche
   « Message envoyé via whatsapp » dans les logs de l'étape *Cycle complet*.
6. **Arrêtez tout planificateur local** (`schedule`, tâche Windows) : il utiliserait une autre base de données et
   enverrait un second message le même jour.

**Déclencheur précis à 11:00 avec cron-job.org (recommandé).** Le planificateur intégré de GitHub n'est pas fiable :
le 7/12/2026, les exécutions de 07:00 et de 10:07 n'ont jamais démarré. Un service de cron externe et gratuit appelle
donc l'API GitHub à l'heure exacte. `daily.yml` n'a plus de `schedule` : le 8/12/2026, GitHub a lancé un cron en retard
à 02:38 et le message est parti en pleine nuit. cron-job.org est désormais le **seul** déclencheur.

1. **Jeton GitHub** : <https://github.com/settings/personal-access-tokens/new> (*Fine-grained token*).
   Nom `cron-job-meteo`, expiration au choix (1 an max), *Repository access* → **Only select repositories** → votre dépôt,
   *Permissions → Repository → Actions* : **Read and write** (rien d'autre). Copiez le jeton : il ne s'affiche qu'une fois.
2. **Compte** sur <https://console.cron-job.org/signup>, puis **Create cronjob** :
   - *URL* : `https://api.github.com/repos/<utilisateur>/<depot>/actions/workflows/daily.yml/dispatches`
   - *Execution schedule* : *Every day at* **11:00**, fuseau **Africa/Casablanca**
   - *Advanced → Request method* : **POST**
   - *Advanced → Headers* :
     `Accept: application/vnd.github+json` · `Authorization: Bearer <votre jeton>` · `X-GitHub-Api-Version: 2022-11-28`
     · `Content-Type: application/json`
   - *Advanced → Request body* : `{"ref":"main","inputs":{"dry_run":"false"}}`
   - *Notifications* : cochez « en cas d'échec ».
3. **Test** : bouton *Test run*. La réponse attendue est **`204 No Content`**, et une exécution
   « workflow_dispatch » apparaît dans l'onglet Actions (« Déjà envoyé aujourd'hui » si le message est déjà parti).
   `401` = jeton invalide ; `403` = permission *Actions* manquante ; `404` = URL ou accès au dépôt incorrect ;
   `422` = corps JSON ou branche incorrects.

Le jeton est stocké **uniquement** dans cron-job.org, jamais dans le dépôt. Renouvelez-le avant son expiration.

En cas d'échec (exécution rouge), GitHub envoie un e-mail. Limites : l'heure de démarrage peut avoir 5 à 30 min de
retard, et la règle WhatsApp des 24 h s'applique toujours (voir § 4.3).
