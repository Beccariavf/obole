# #52 — Rendement du dividende « en vigueur » (sans pics de calendrier)

> **Statut :** en cours · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟠
> **Branche proposée :** `feat/dividende-en-vigueur` · **Taille :** ~1 session
> **Plan :** `aidd_docs/tasks/2026_12/2026_12_17_dividende-en-vigueur/plan.md`

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Le rendement du dividende était la somme des versements des 365 derniers jours / cours
(`engine/dividends.py::rolling_yield_series`, `ttm_per_share`). Cette fenêtre glissante crée
des pics quand une date de versement glisse (L'Oréal 07/2020 → 04/2021 : deux dividendes
dans la fenêtre), des creux à 0 quand l'écart dépasse 365 jours (ACA 05/2021 → 05/2022),
et additionne deux exercices au passage à l'acompte (ACA 2026 : solde 1,13 € + acompte
0,57 € → 11,4 % au lieu de ~7,6 %). Le rendement `yield_pct` était aussi lu tel quel de
`identity.dividend_yield` (yfinance `dividendYield`, 11,22 % pour ACA).

## 2. Objectif

Un seul chemin de calcul dans `engine/dividends.py` : le rendement vaut la somme des k
derniers versements en vigueur (k = cadence déduite des années civiles passées), avec
exclusion des versements exceptionnels et conservation du rendement d'avant un acompte
jusqu'à son solde. L'utilisateur peut marquer un versement (acompte / exceptionnel) dans
la section Dividende ; ces marques sont persistées, sauvegardées et lues à la requête.

## 3. Non-objectifs

- Pas de rattachement à un exercice comptable : la règle « k derniers versements » s'en passe.
- Aucun outil MCP d'écriture pour les marques (lecture seule dans le payload partagé).
- Pas de modification de la régression, de `distance_sigma`, des moyennes mobiles, de la
  watchlist au-delà de ce qui lit déjà `dividend_yield` enregistré, de l'ESEF ni du Quantitatif.
- Pas de modification des données dans la base réelle (`cache.sqlite`).

## 4. Exigences

- 4.1 `engine/dividends.py` expose `payment_cadence`, `in_force_per_share`,
  `in_force_yield_series`, `rhythm_alerts` ; l'ancienne fenêtre glissante ne subsiste pas.
- 4.2 `yield_pct` = dividende en vigueur au dernier cours / dernier cours brut × 100,
  arrondi à 2 décimales ; `identity.dividend_yield` n'alimente plus ce champ. Payout et
  dernier paiement restent lus de l'identité.
- 4.3 Table `dividend_marks` (migration v11 → v12), helpers `cache`, registre de sauvegarde
  (`dividend_marks`), routes REST `GET/PUT/DELETE /api/dividends/{ticker}/marks…`.
- 4.4 `fundamentals.dividend` porte `marks`, `rhythm_alerts`, `cadence` (et `events`) ;
  `/api/meta` expose `dividend.mark_kinds` depuis `config.DIVIDEND_MARK_KINDS`.
- 4.5 Front : carte « Versements » (12 derniers versements, date FR, montant, sélecteur
  Ordinaire / Acompte / Exceptionnel), bandeau neutre de rythme, ligne concernée mise en
  évidence, info-bulle ⓘ sous le graphe Dividend Yield.
- 4.6 `services/portfolio.py` calcule `dps_ttm` avec `in_force_per_share`.

## 5. Critères d'acceptation

- [x] Tous les rendements (graphes `div_yield`/`sh_yield`, `yield_pct` du Résumé et de la
      section Dividende, `valuation_calc.dividend_yield`, `dps_ttm` du portefeuille)
      passent par `engine/dividends.py`.
- [x] `identity.dividend_yield` n'alimente plus `yield_pct`.
- [x] Marques persistées (migration v11 → v12, sauvegarde/restauration, table absente d'une
      archive ancienne tolérée), jamais écrites par le MCP.
- [x] Signal « rythme de versement à vérifier » exposé et affiché avec le moyen de marquer.
- [x] Tests de la règle (L'Oréal, ACA, BNP, TotalEnergies, Pernod, cas limites) verts ;
      calibration Pernod (`pytest -m network`) verte.
- [x] Ancienne fenêtre glissante supprimée du code de production (aucun appelant résiduel).

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) reste verte : la régression n'est pas touchée.
- Constantes dans `config.py` uniquement ; aucun seuil ni type de marque littéral côté JS
  (`DIVIDEND_MARK_KINDS` servi par `/api/meta`).
- Bleu = bien, rouge = mal ; le bandeau de rythme et la ligne mise en évidence restent
  neutres (ou pêche), jamais bleu/rouge ; aucune couleur littérale hors `:root`.
- Aucun texte sous 12 px ; carte lisible à 390 px.

## 7. Jalons

- **J1** — Règle « dividende en vigueur », constantes et tests engine.
- **J2** — Persistance `dividend_marks` (table, migration, backup), service, routes REST,
  `/api/meta`.
- **J3** — Branchement services (analyse, portefeuille, sérialisation), front (carte
  Versements, marques, bandeau, info-bulle), tests front.
- **J4** — Documentation, preuve réelle ACA, portes complètes et PR en brouillon.

## 8. Note de reprise

- **Plan** : `aidd_docs/tasks/2026_12/2026_12_17_dividende-en-vigueur/plan.md` (plan validé
  par l'utilisateur, exécuté en autonome jusqu'à la PR en brouillon).
- **Branche** : `feat/dividende-en-vigueur`.
- **État** : implémentation, tests, documentation et preuve serveur livrés ; revue
  indépendante et PR en brouillon à clore. Impact Pernod 🟠 : `pytest -m network` obligatoire.
