# Schéma de l'architecture — Assistant météo quotidien

Chaîne complète : **déclencheur → traitement → IA → intégrations externes → résultat**, avec les données échangées à chaque étape.

## 1. Vue d'ensemble

```mermaid
flowchart TD
    subgraph D["1 · Déclencheur"]
        CJ["cron-job.org<br/>chaque jour 11:00 (Africa/Casablanca)<br/>POST API workflow_dispatch"]
        CRON["Secours : cron GitHub Actions<br/>11:07 · 11:37 · 12:17 · 12:47 UTC"]
    end

    subgraph T["2 · Traitement (Python sur GitHub Actions, déterministe)"]
        GUARD{"Déjà envoyé<br/>aujourd'hui ?"}
        W["weather.py<br/>normalisation météo"]
        C["categories.py<br/>choix de la catégorie"]
        P["generator.py<br/>prompt + angle"]
        V["validation JSON<br/>format, longueur, emoji"]
        S["similarity.py<br/>anti-doublons 365 j"]
        F["Fallback<br/>modèles de texte"]
    end

    subgraph IA["3 · IA"]
        G["Google Gemini<br/>gemini-3.5-flash-lite"]
    end

    subgraph EXT["4 · Intégrations externes"]
        OWM["OpenWeatherMap<br/>(Open-Meteo en secours + UV)"]
        DB[("SQLite<br/>meteo_history.db")]
        IB["Infobip<br/>WhatsApp"]
        TG["Telegram<br/>Bot API"]
        DC["Discord<br/>bot, message privé"]
    end

    subgraph R["5 · Résultat"]
        MSG["📱 Message météo + conseil<br/>sur les 3 canaux"]
        REP["Rapport GitHub Actions<br/>+ e-mail si échec"]
    end

    CJ --> GUARD
    CRON -.-> GUARD
    GUARD -- oui --> REP
    GUARD -- non --> W
    W <--> OWM
    W --> C
    DB -- "catégories 30 j" --> C
    C --> P
    DB -- "20 derniers conseils" --> P
    P --> G
    G --> V
    V -- "invalide" --> P
    V --> S
    DB -- "conseils 365 j" --> S
    S -- "doublon > 0,55 : nouvel angle (max 4)" --> P
    G -. "panne 429 / 5xx" .-> F
    S -. "4 essais épuisés" .-> F
    S -- "unique" --> DB
    F --> DB
    DB --> IB & TG & DC
    IB & TG & DC --> MSG
    MSG --> REP
```

## 2. Séquence d'une exécution, avec les données échangées

```mermaid
sequenceDiagram
    autonumber
    participant CJ as cron-job.org
    participant GH as GitHub Actions
    participant APP as main.py (orchestration)
    participant DB as SQLite
    participant OWM as OpenWeatherMap
    participant OM as Open-Meteo
    participant GEM as Gemini
    participant OUT as WhatsApp · Telegram · Discord

    CJ->>GH: 11:00 · POST /actions/workflows/daily.yml/dispatches<br/>{ref: main, inputs: {dry_run: false}}
    GH->>APP: python -m meteo_assistant.main run
    APP->>DB: SELECT status WHERE date = aujourd'hui
    DB-->>APP: aucun / sent
    Note over APP: si sent → arrêt (jamais deux envois par jour)
    APP->>OWM: GET forecast?lat&lon&appid&units=metric&lang=fr
    OWM-->>APP: list[] de créneaux 3 h (temp, humidité, vent, pop, rain.3h)
    APP->>OM: GET forecast?daily=uv_index_max
    OM-->>APP: uv_index_max
    Note over APP: dict normalisé {temp_min, temp_max, rain_prob, rain_mm, uv_max, …}
    APP->>DB: catégories des 30 derniers jours, 20 derniers conseils, conseils 365 j
    Note over APP: catégorie déterministe (filtres pluie/UV/chaleur, ≠ veille)
    loop max 4 essais
        APP->>GEM: POST generateContent (x-goog-api-key)<br/>systemInstruction + contents + responseSchema
        GEM-->>APP: candidates[0].content.parts[0].text = {"weather_summary","advice","category"}
        Note over APP: validation JSON + score de similarité ≤ 0.55 ?
    end
    APP->>DB: INSERT message (status = pending, source = ai|fallback)
    APP->>OUT: envoi sur chaque canal (3 essais par canal)
    OUT-->>APP: identifiants des messages
    APP->>DB: UPDATE status = sent, canaux réussis<br/>(si un canal échoue : failed, seul ce canal est relancé)
    APP-->>GH: sortie console + logs
    GH->>GH: rapport du jour (Step Summary) + commit meteo_history.db
```

## 3. Données échangées

| De → vers | Format | Contenu principal |
|---|---|---|
| GitHub Actions → `main.py` | variables d'environnement | secrets (clés), ville, coordonnées, canal, seuils |
| `weather.py` → OpenWeatherMap | requête HTTP GET | `lat`, `lon`, `appid`, `units=metric`, `lang=fr` |
| OpenWeatherMap → `weather.py` | JSON | `list[].main.temp`, `humidity`, `wind.speed`, `pop`, `rain.3h`, `weather[0].description` |
| Open-Meteo → `weather.py` | JSON | `daily.uv_index_max` (ou toute la météo en secours) |
| `weather.py` → reste du programme | dict Python | `date, city, source, temp_current, temp_min, temp_max, humidity, wind_kmh, rain_mm, rain_prob, uv_max, description` |
| `generator.py` → Gemini | JSON (REST) | `systemInstruction`, `contents` (météo, catégorie, angle, conseils à éviter), `generationConfig.responseSchema` |
| Gemini → `generator.py` | JSON imposé | `{"weather_summary": str, "advice": str, "category": str}` |
| cron-job.org → GitHub | JSON (REST) | `{"ref": "main", "inputs": {"dry_run": "false"}}` (jeton `Authorization: Bearer`) |
| `sender.py` → Infobip | JSON (REST) | `{"from": expéditeur, "to": destinataire, "content": {"text": message}}` |
| `sender.py` → Telegram | JSON (REST) | `sendMessage` : `{"chat_id", "text"}` |
| `sender.py` → Discord | JSON (REST) | ouverture du MP (`recipient_id`), puis `{"content": message}` (`Authorization: Bot`) |
| Infobip → `sender.py` | JSON | `messageId`, `status.groupName` (PENDING / REJECTED…) |
| programme ↔ SQLite | lignes SQL | table `messages` : date, catégorie, météo JSON, texte, conseil, similarité, essais, source, statut, `messageId` |

## 4. Répartition IA / déterministe

| Étape | IA ? | Pourquoi |
|---|---|---|
| Récupération et calculs météo | non | données chiffrées : elles doivent être exactes |
| Choix de la catégorie | non | règles explicites et testables (pluie ≥ 40 %, UV ≥ 5, chaleur ≥ 28 °C, rotation sur 30 j) |
| **Rédaction du message** | **oui (Gemini)** | seule étape créative |
| Détection des doublons | non | similarité mesurable (cosinus des trigrammes + Jaccard) |
| Stockage, envoi, planification | non | fiabilité, rejouabilité |
