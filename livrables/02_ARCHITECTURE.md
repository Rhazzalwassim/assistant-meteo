# Schéma de l'architecture — Assistant météo quotidien

Chaîne complète : **déclencheur → traitement → IA → intégrations externes → résultat**, avec les données échangées à chaque étape.

## 1. Vue d'ensemble

```mermaid
flowchart LR
    subgraph D["1 · Déclencheur"]
        CRON["GitHub Actions<br/>cron 10:07 · 10:37 · 11:17 · 12:47 UTC<br/>(Maroc = UTC+0)"]
        MAN["Déclenchement manuel<br/>Run workflow / CLI run"]
    end

    subgraph T["2 · Traitement (Python, déterministe)"]
        GUARD{"Déjà envoyé<br/>aujourd'hui ?"}
        W["weather.py<br/>normalisation météo"]
        C["categories.py<br/>choix de la catégorie"]
        P["generator.py<br/>construction du prompt"]
        V["generator.py<br/>validation JSON"]
        S["similarity.py<br/>anti-doublons 365 j"]
        F["Fallback<br/>modèles de texte"]
    end

    subgraph IA["3 · IA"]
        G["Google Gemini<br/>generateContent<br/>gemini-3.5-flash-lite"]
    end

    subgraph EXT["4 · Intégrations externes"]
        OWM["OpenWeatherMap<br/>/data/2.5/forecast"]
        OM["Open-Meteo<br/>secours + UV"]
        IB["Infobip<br/>WhatsApp API"]
        TG["Telegram Bot API<br/>(canal alternatif)"]
        DB[("SQLite<br/>meteo_history.db<br/>commité dans le dépôt")]
    end

    subgraph R["5 · Résultat"]
        WA["📱 Message WhatsApp<br/>météo + conseil"]
        REP["Rapport GitHub Actions<br/>+ e-mail en cas d'échec<br/>+ logs/assistant.log"]
    end

    CRON --> GUARD
    MAN --> GUARD
    GUARD -- oui --> REP
    GUARD -- non --> W
    W <--> OWM
    W <-. "échec 401/429/5xx" .-> OM
    W --> C
    DB -- "catégories 30 j" --> C
    C --> P
    DB -- "20 derniers conseils" --> P
    P --> G
    G --> V
    V -- "JSON invalide" --> P
    V --> S
    DB -- "conseils 365 j" --> S
    S -- "doublon (> 0.55)<br/>nouvel angle, max 4 essais" --> P
    G -. "429 / 5xx / bloqué" .-> F
    S -. "4 essais épuisés" .-> F
    S -- "unique" --> DB
    F --> DB
    DB -- "message pending" --> IB
    DB -. "si CHANNEL=telegram" .-> TG
    IB --> WA
    TG -.-> WA
    IB -- "messageId, statut" --> DB
    DB --> REP
```

## 2. Séquence d'une exécution, avec les données échangées

```mermaid
sequenceDiagram
    autonumber
    participant GH as GitHub Actions
    participant APP as main.py (orchestration)
    participant DB as SQLite
    participant OWM as OpenWeatherMap
    participant OM as Open-Meteo
    participant GEM as Gemini
    participant IB as Infobip WhatsApp

    GH->>APP: cron 10:07 UTC → python -m meteo_assistant.main run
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
    APP->>IB: POST /whatsapp/1/message/text (Authorization: App …)<br/>{from, to, content.text}
    IB-->>APP: 200 {messageId, status.groupName = PENDING}
    APP->>DB: UPDATE status = sent, provider_message_id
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
| `sender.py` → Infobip | JSON (REST) | `{"from": expéditeur, "to": destinataire, "content": {"text": message}}` |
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
