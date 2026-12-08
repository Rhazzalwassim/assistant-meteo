# Réponses préparées pour le formulaire (structure du rapport)

> Le formulaire Google exige une connexion : ses questions exactes n'ont pas pu être lues.
> Les réponses ci-dessous suivent la structure du rapport (Problème → Outils → … → Hébergement).
> Copiez chaque bloc dans le champ correspondant du formulaire. Les liens et chiffres sont réels.

---

## Titre du projet
**Assistant météo quotidien intelligent** : chaque matin, un message WhatsApp avec la météo de Rabat et un conseil
original, jamais répété pendant 365 jours.

## 1. Problème
Chaque matin, on consulte la météo sans savoir quoi en faire concrètement : faut-il un parapluie, comment s'habiller,
faut-il prévoir une gourde ? Les applications météo donnent des chiffres, pas des conseils, et les conseils génériques
se répètent vite.

**Objectif** : recevoir automatiquement chaque matin, sur WhatsApp, un message court (3 à 5 lignes) qui :
1. résume la météo réelle du jour pour sa ville ;
2. donne **un conseil pratique adapté** à cette météo ;
3. ne répète **jamais** un conseil des 365 derniers jours, ni mot pour mot ni en paraphrase ;
4. fonctionne **sans intervention ni ordinateur allumé**, et résiste aux pannes des services utilisés.

## 2. Outils utilisés
| Outil | Rôle |
|---|---|
| Python 3.11 | langage du projet |
| OpenWeatherMap (+ Open-Meteo en secours) | données météo |
| **Google Gemini** (`gemini-3.5-flash-lite`, API REST) | **rédaction du message (seule étape IA)** |
| SQLite | historique des messages (anti-doublons, rotation des catégories) |
| Infobip WhatsApp API, Telegram Bot API, webhook Discord | envoi du message (un ou plusieurs canaux) |
| **GitHub Actions** | hébergement et déclenchement quotidien, gratuit, sans serveur |
| n8n | version « no-code » équivalente du workflow (export JSON fourni) |
| pytest | 85 tests automatisés |
| Claude Code | assistant de développement utilisé pour construire le projet |

## 3. Prérequis
- Python 3.10+ et Git
- Comptes gratuits : Google AI Studio (clé Gemini), OpenWeatherMap, Infobip (essai) ou Telegram, GitHub
- Un téléphone avec WhatsApp
- Détail complet : `livrables/03_ENVIRONNEMENT_ET_DEPENDANCES.md` et `livrables/04_REGISTRE_CREDENTIALS.md`

## 4. Configuration
Toute la configuration est dans `.env` en local et dans les **Secrets GitHub** en production. Aucune clé n'est écrite dans le code.
Variables principales : `GEMINI_API_KEY`, `WEATHER_API_KEY`, `INFOBIP_API_KEY`, `INFOBIP_BASE_URL`,
`INFOBIP_WHATSAPP_SENDER`, `WHATSAPP_TO`, `CITY_NAME=Rabat`, `TIMEZONE=Africa/Casablanca`, `SIMILARITY_THRESHOLD=0.55`,
`MAX_ATTEMPTS=4`. Le script `scripts/check_keys.py` vérifie chaque clé sans jamais l'afficher.

## 5. Entrée
- **Déclencheur** : cron-job.org appelle l'API GitHub chaque jour à 11:00 (heure du Maroc). C'est le seul déclencheur : la planification de GitHub Actions a été retirée.
- **Données** : prévisions OpenWeatherMap (créneaux de 3 h), indice UV Open-Meteo, historique SQLite (catégories des 30 derniers jours, conseils des 365 derniers jours).
- **Exemple de données normalisées** :
  `{"city": "Rabat", "temp_min": 11.4, "temp_max": 16.8, "rain_prob": 20, "rain_mm": 0.5, "uv_max": 3.8, "description": "légère pluie"}`

## 6. Prompt(s)
Un seul appel à Gemini, avec une sortie **JSON imposée** (`responseSchema` : `weather_summary`, `advice`, `category`).
- **Instruction système** : assistant météo amical ; langue imposée ; 3 à 5 lignes ; 1 emoji au maximum ; conseil unique,
  concret, dans la catégorie imposée ; ne pas répéter ni paraphraser les conseils fournis ; réponse JSON uniquement.
- **Message utilisateur** : ville, jour et date, toutes les données météo, **catégorie imposée** (choisie par le programme,
  pas par l'IA), **angle imposé** (astuce pratique, fait surprenant, question au lecteur, mini-défi…), et liste des
  20 derniers conseils à ne pas répéter.
- **En cas de doublon** : on ajoute le conseil trop proche à éviter et on change d'angle. C'est ce qui crée de la variété,
  sans utiliser le paramètre `temperature`, déprécié sur les modèles récents.
- Texte exact des prompts : `TUTORIAL.md`, § 6.

## 7. Workflow
Déclencheur → garde-fou (déjà envoyé aujourd'hui ?) → météo → catégorie déterministe → prompt → Gemini →
validation JSON → contrôle de similarité sur 365 jours (régénération, 4 essais au maximum) → fallback par modèles de texte si besoin →
enregistrement → envoi WhatsApp → statut et rapport.
Schéma complet avec les données échangées : `livrables/02_ARCHITECTURE.md`.

## 8. Étapes d'implémentation
1. Configuration et sécurité des clés (`.env`, `.gitignore`, masquage dans les logs)
2. Module météo (OpenWeatherMap + secours Open-Meteo, 3 essais avec backoff)
3. Choix déterministe de la catégorie
4. Similarité (cosinus des trigrammes + Jaccard, sans accents ni mots vides)
5. Stockage SQLite
6. Génération Gemini (prompt, validation, boucle de régénération, fallback)
7. Envoi Infobip / Telegram / console
8. Orchestration et interface en ligne de commande (`run`, `--dry-run`, `schedule`, `approve`, `history`, `stats`)
9. Tests (85), simulation sur 365 jours, hébergement GitHub Actions, export n8n

Chaque module a été testé avant de passer au suivant. Tutoriel pas à pas : `TUTORIAL.md`.

## 9. Sortie
Message réel reçu sur WhatsApp, envoyé depuis GitHub Actions le 7 décembre 2026 :
> Météo Rabat : légère pluie, 11,4–16,8 °C, catégorie « vêtements », rédigé par Gemini dès le 1er essai, similarité max 0,10.

Premier envoi **entièrement automatique** (déclenché par cron-job.org, sans aucune action manuelle) : le 7 décembre 2026 à 11:00:04, message reçu à 11:00:18.

Résultats de la simulation sur 365 jours (`python scripts/simulate_year.py`) :
| Indicateur | Valeur |
|---|---|
| Messages envoyés | 365 / 365 |
| Doublons et paraphrases bloqués | 439 |
| JSON invalides régénérés | 24 |
| **Doublons restants** | **0** |
| Même catégorie deux jours de suite | **0** |
| Taux de fallback | 19,5 %, dû au faux LLM de la simulation, qui recopie volontairement d'anciens conseils dans 35 % des cas |

## 10. Erreurs rencontrées et solutions
| Problème | Cause | Solution |
|---|---|---|
| Gemini écrivait « samedi » un dimanche | le prompt ne donnait que la date | jour de la semaine calculé en Python et ajouté au prompt |
| Message enregistré au mauvais jour | **le Maroc est passé en UTC+0 le 20/09/2026** ; base des fuseaux locale périmée | `tzdata ≥ 2026.3` imposé partout, horaires recalés |
| Message WhatsApp accepté mais non reçu | numéro de test Infobip : il faut d'abord envoyer le mot-clé, puis respecter la fenêtre de 24 h | envoi du mot-clé, puis « ok » quotidien ; Telegram proposé comme alternative |
| Aucun envoi à 07:00 ni à 10:07 | le planificateur de GitHub Actions n'est pas garanti : il a sauté les exécutions | déclencheur externe cron-job.org (API `workflow_dispatch`) à 11:00 |
| Message reçu à 02:38 (8/12) | GitHub a lancé un cron de secours avec ~14 h de retard, après minuit : nouveau jour, donc envoi | crons GitHub supprimés ; cron-job.org est le seul déclencheur |
| Clés invalides après déplacement du projet | `.env` écrasé par le modèle `.env.example` | `.env` reconstruit, et avertissement ajouté dans la documentation |

## 11. Hébergement
**GitHub Actions** (gratuit) : l'exécution se fait sur les serveurs de GitHub, sans PC allumé. L'historique SQLite est commité dans
le dépôt après chaque exécution. Un rapport quotidien s'affiche dans l'onglet Actions, et un e-mail est envoyé en cas d'échec.
Alternatives documentées : VPS avec systemd ou cron, Planificateur de tâches Windows, n8n.

## 12. Bilan / réflexion
- **Ce qui marche bien** : séparer l'IA (rédaction) du déterministe (chiffres, règles, envoi) rend le système fiable
  et testable. L'IA ne peut ni inventer la météo ni choisir la catégorie, et une panne de l'IA ne bloque jamais l'envoi.
- **Ce que j'ai appris** : un service gratuit n'offre aucune garantie (horaires GitHub non garantis, fenêtre
  WhatsApp de 24 h) ; il faut prévoir des secours. Les fuseaux horaires évoluent aussi : le changement de 2026 au Maroc en est un exemple.
- **Limites** : la fenêtre WhatsApp de 24 h oblige à répondre chaque jour (Telegram ou un template WhatsApp payant
  la supprime) ; l'heure d'envoi peut varier de quelques minutes à cause de GitHub.
- **Améliorations possibles** : passer sur Telegram, ajouter plusieurs villes ou destinataires, permettre de noter les conseils
  pour orienter les suivants.

## Liens à fournir
- Dépôt GitHub : `https://github.com/Rhazzalwassim/assistant-meteo` (privé : inviter l'enseignant, ou le rendre public
  après avoir vérifié qu'il ne contient aucun secret ni numéro personnel)
- Tutoriel : `TUTORIAL.md` · Workflow n8n : `n8n/assistant_meteo_n8n.json` · Vidéo : *(lien à ajouter)*
