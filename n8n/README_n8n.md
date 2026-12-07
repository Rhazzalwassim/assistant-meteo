# Version n8n du workflow

`assistant_meteo_n8n.json` est l'export n8n de l'automatisation. Il reproduit **la même logique** que la version
Python hébergée sur GitHub Actions : mêmes API, même prompt, mêmes règles de catégorie, même anti-doublons, même fallback.

## Les 15 nœuds

```mermaid
flowchart LR
    A["⏰ Chaque jour à 10:07"] --> B["Configuration et garde-fou<br/>(déjà envoyé ? -> stop)"]
    B --> C["OpenWeatherMap (prévisions)"] --> D["Open-Meteo (UV et secours)"]
    D --> E["Normaliser météo et catégorie"] --> F["Préparer la requête Gemini"]
    F --> G["Gemini generateContent"] --> H["Valider le JSON et les doublons"]
    H --> I{"Envoyer ?"}
    I -- oui --> M["Message final"]
    I -- non --> J{"Régénérer ?"}
    J -- oui --> K["Attendre 5 s"] --> F
    J -- non --> L["Fallback (modèles de texte)"] --> M
    M --> N["Infobip WhatsApp"] --> O["Enregistrer le statut d'envoi"]
```

| Python (GitHub) | n8n |
|---|---|
| cron GitHub Actions | nœud *Schedule Trigger* (`7 10 * * *`, fuseau du workflow : `Africa/Casablanca`) |
| `weather.py` | 2 nœuds *HTTP Request* + nœud *Code* « Normaliser » |
| `categories.py` | nœud *Code* « Normaliser météo et catégorie » |
| `generator.py` (prompt, boucle de 4 essais) | nœuds « Préparer » → « Gemini » → « Valider » → *IF* → *Wait* → retour à « Préparer » |
| `similarity.py` | nœud *Code* « Valider le JSON et les doublons » (même formule, mêmes mots vides) |
| SQLite `meteo_history.db` | `$getWorkflowStaticData('global').history` (données persistantes du workflow) |
| `sender.py` (Infobip) | nœud *HTTP Request* « Infobip WhatsApp » |
| `.env` / Secrets GitHub | **Credentials n8n** (aucune clé dans le JSON) |

## Importer et configurer

1. Dans n8n : **Workflows → Import from File**, puis choisir `assistant_meteo_n8n.json`.
2. Créer les 3 credentials (*Credentials → Add credential*) :

   | Nom à donner | Type | Champ « Name » | Champ « Value » |
   |---|---|---|---|
   | `OpenWeatherMap appid` | **Query Auth** | `appid` | clé OpenWeatherMap |
   | `Gemini API key` | **Header Auth** | `x-goog-api-key` | clé Gemini |
   | `Infobip App key` | **Header Auth** | `Authorization` | `App ` suivi de la clé Infobip |

3. Ouvrir les nœuds *OpenWeatherMap*, *Gemini* et *Infobip*, puis sélectionner le credential correspondant. Le JSON contient
   l'identifiant fictif `REMPLACER`.
4. Ouvrir **Configuration et garde-fou** et remplacer `whatsappTo` par votre numéro. Ajustez si besoin la ville,
   les coordonnées et l'expéditeur.
5. **Test** : *Execute workflow*. ⚠️ Les données persistantes (historique) ne sont **enregistrées que lors des exécutions
   de production**, c'est-à-dire avec le workflow **activé** : un test manuel n'empêche pas l'envoi du jour.
6. Activer le workflow (interrupteur **Active**).

## Vérification

`node n8n/test_n8n_nodes.js` exécute le **code réel des nœuds**, lu directement dans le JSON, en simulant n8n et les API
(10 scénarios : cas normal, double envoi, doublon puis régénération, JSON invalide, 429, 500, réponse bloquée,
secours Open-Meteo, Infobip REJECTED).

> Limite honnête : ce banc de test valide la **logique** des nœuds *Code* et la structure du JSON, mais le workflow n'a pas été
> importé dans une instance n8n réelle pendant le projet. La version **en production** est la version Python sur GitHub Actions.

## Régénérer le JSON

Le code des nœuds est dans `n8n/src/*.js`. Après une modification :

```bash
python n8n/build_workflow.py
node n8n/test_n8n_nodes.js
```
