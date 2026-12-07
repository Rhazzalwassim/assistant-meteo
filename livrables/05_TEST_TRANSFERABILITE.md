# Test de transférabilité

But : vérifier qu'**une autre personne**, avec **uniquement les documents fournis**, peut installer et faire fonctionner
l'automatisation sur sa propre machine et avec ses propres comptes, puis en tirer une réflexion.

> Ce test doit être **réellement effectué** avec un ami : les sections 4 et 5 sont à remplir avec ses réponses
> et vos observations. N'inventez pas de résultats.

## 1. Ce qu'on fournit au testeur (et rien d'autre)

- [ ] Le lien du dépôt (ou une archive ZIP **sans** `.env` ni `meteo_history.db`)
- [ ] `README.md` (installation rapide) et `TUTORIAL.md` (pas à pas complet)
- [ ] `livrables/03_ENVIRONNEMENT_ET_DEPENDANCES.md`
- [ ] `livrables/04_REGISTRE_CREDENTIALS.md`
- [ ] `livrables/02_ARCHITECTURE.md`
- [ ] (option) `n8n/assistant_meteo_n8n.json` + `n8n/README_n8n.md`

**Ne jamais transmettre vos propres clés.** Le testeur crée ses comptes (Gemini, OpenWeatherMap, Telegram de préférence :
c'est plus simple qu'Infobip pour un test).

## 2. Consignes données au testeur

> « Avec ces documents uniquement, fais fonctionner l'assistant pour **ta ville** et **ton téléphone**.
> Je reste à côté de toi mais je ne t'aide que si tu es bloqué plus de 10 minutes : note chaque blocage. »

## 3. Mesures (critères de réussite)

| # | Étape | Critère de réussite | Réussi ? | Temps | Aide nécessaire ? |
|---|---|---|---|---|---|
| 1 | Installation | `pip install -r requirements.txt` sans erreur | ☐ | | |
| 2 | Tests | `pytest -v` → 85 passed | ☐ | | |
| 3 | Clés | `python scripts/check_keys.py` → tout OK | ☐ | | |
| 4 | Dry-run | `run --dry-run` affiche un message cohérent pour **sa** ville | ☐ | | |
| 5 | Envoi réel | message reçu sur **son** téléphone (Telegram ou WhatsApp) | ☐ | | |
| 6 | Hébergement (option) | workflow GitHub Actions vert sur **son** dépôt | ☐ | | |
| 7 | n8n (option) | workflow importé, credentials créés, exécution réussie | ☐ | | |

## 4. Questionnaire du testeur (à remplir par l'ami)

1. Temps total pour obtenir le premier message : ______
2. À quelle étape as-tu été bloqué, et pourquoi ? ______
3. Qu'est-ce qui manquait ou était mal expliqué dans les documents ? ______
4. La création des clés (Gemini, OpenWeatherMap, Telegram ou Infobip) était-elle claire ? (1 à 5) : ___
5. Le message reçu est-il utile ? Le conseil est-il pertinent pour ta météo ? (1 à 5) : ___
6. L'utiliserais-tu tous les jours ? Pourquoi ? ______
7. Une amélioration à proposer : ______

## 5. Réflexion sur l'expérience (à rédiger par vous après le test)

- **Ce qui s'est bien transféré** : …
- **Points de friction observés** : …
  *Points à surveiller en priorité, car ce sont les plus probables :*
  - délai d'activation de la clé OpenWeatherMap (jusqu'à 2 h, erreur 401) ;
  - nom du modèle Gemini (404 s'il a changé, d'où `list_gemini_models.py`) ;
  - Infobip : mot-clé du numéro de test et fenêtre de 24 h, ce qui rend Telegram plus simple pour un nouvel utilisateur ;
  - portée `workflow` oubliée lors de `gh auth login` (push des workflows refusé) ;
  - fuseau horaire : `tzdata` doit être en version ≥ 2026.3.
- **Ce que j'ai corrigé dans la documentation après le test** : …
- **Conclusion** : l'automatisation est-elle transférable sans l'auteur ? Avec quel niveau d'effort ? …
