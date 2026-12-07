# Script de la vidéo de démonstration (3 minutes environ)

Outil conseillé : l'**Outil Capture d'écran** de Windows en mode vidéo (Win + Maj + R) ou OBS Studio, avec la voix
enregistrée en même temps. Avant de filmer, fermez `.env` et vérifiez qu'**aucune clé ni numéro complet** n'apparaît à l'écran.

| Temps | À l'écran | À dire (en substance) |
|---|---|---|
| 0:00–0:20 | Le message WhatsApp reçu ce matin, sur le téléphone ou WhatsApp Web | « Chaque matin, je reçois automatiquement la météo de Rabat et un conseil qui ne se répète jamais. Voici comment ça marche. » |
| 0:20–0:50 | `livrables/02_ARCHITECTURE.md` rendu sur GitHub (schéma) | Parcourir le schéma : déclencheur GitHub → météo → catégorie → Gemini → anti-doublons → WhatsApp. Insister : « l'IA ne fait que rédiger, tout le reste est déterministe ». |
| 0:50–1:20 | VS Code : `generator.py` (le prompt) puis `similarity.py` | Montrer la catégorie imposée, l'angle et la liste des conseils à éviter ; expliquer le score de similarité et le seuil de 0,55. |
| 1:20–1:50 | Terminal : `python -m meteo_assistant.main run --dry-run` | Lancer la commande en direct : météo réelle, catégorie, source « ai », similarité affichée. |
| 1:50–2:15 | Terminal : `pytest -q`, puis `python scripts/simulate_year.py` | « 85 tests réussis. Sur une année simulée : 439 doublons bloqués, 0 doublon restant. » |
| 2:15–2:40 | GitHub → onglet **Actions** → exécution du jour → rapport « ✅ Message météo envoyé » | « C'est hébergé sur GitHub Actions : mon PC peut être éteint. Chaque exécution laisse un rapport et l'historique est sauvegardé. » |
| 2:40–2:55 | n8n : workflow importé (ou capture du schéma `n8n/README_n8n.md`) | « La même automatisation existe en version n8n, exportée en JSON. » |
| 2:55–3:00 | Retour au message WhatsApp | « Merci ! » |

**Astuce** : pour la séquence `run --dry-run`, préparez le terminal à l'avance dans le dossier du projet. La commande prend
environ 4 secondes.
