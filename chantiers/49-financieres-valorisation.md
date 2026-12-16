# #49 — Financières : métriques métier et valorisation des banques et assurances

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟠
> **Branche proposée :** `feat/financieres-valorisation` · **Taille :** 2 jalons

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Constats faits sur les fiches Crédit Agricole (`ACA.PA`) et AXA (`CS.PA`) servies par
`GET /api/stock/<t>` :

- Le schéma financier ne compte que **cinq lignes** (`config.FINANCIAL_METRICS`,
  `src/obole/config.py:751`) : total de l'actif, actif net, bénéfice net, ROA, ROE.
- La carte Valorisation du Résumé affiche P/E, P/B, rendement et dividende annuel à « -- »
  alors que yfinance les fournit (ACA : `trailingPE` 7,2, `priceToBook` 0,56). Cause : le
  snapshot de marché est lu dans le cache `info` au moment où les comptes sont mis en cache
  (`src/obole/data/yahoo.py:372`), puis figé 7 jours dans `Fundamentals.market` ; un cache
  `info` froid à cet instant vide durablement ces lignes. Le défaut n'est pas propre aux
  financières (il dépend de l'ordre des appels). Même cause pour `dividend.yield_pct`
  (`yahoo.py:406`).
- La calculatrice de prix juste et la section Valorisation sont **vides** : pas de
  `BNPA dilué` dans le schéma financier, et `valuation_rows` est sauté pour les financières
  (`yahoo.py:371`, `services/analysis.py:241`).
- Le Résumé affiche des métriques sans objet : « Croissance du CA » pour une banque, ROIC
  pour un assureur, Dette nette/EBITDA, couverture d'intérêts.
- Les années du tableau sont croissantes pour ACA et **décroissantes** pour AXA.
- yfinance donne un rendement de 11,2 % pour ACA (dividende cumulé aberrant).

Ce que yfinance expose pour ces deux valeurs : `Operating Revenue`, `Operating Expense`,
`Net Income Common Stockholders`, `Goodwill And Other Intangible Assets`, `Tangible Book
Value`, `Ordinary Shares Number`, `Stockholders Equity`. Ce qu'il n'expose pas : coût du
risque, encours de crédits, CSM (IFRS 17), CET1, Solvabilité II — le chantier #50 (comptes
officiels ESEF) les fournira, la saisie manuelle et l'import piloté par l'IA dès maintenant.

## 2. Objectif

Une banque ou une assurance a une fiche **juste** (aucune métrique sans objet, multiples
présents) et **valorisable** : BPA, actif net tangible par action, P/TBV, ROTE, indicateurs
métier (coût du risque et coefficient d'exploitation pour une banque, croissance de la CSM
pour un assureur, CET1 / Solvabilité II), et une calculatrice qui propose le PER et le
**P/TBV justifié par le ROTE**.

## 3. Non-objectifs

- Pas de collecte ESEF (chantier #50) : ici, les postes absents de yfinance restent vides
  tant qu'ils ne sont pas saisis ou importés.
- Pas de nouvel outil MCP d'écriture : CET1 et Solvabilité II passent par l'import piloté
  existant (`propose_import`, validation humaine) et la saisie manuelle.
- Pas de retraitement des titres subordonnés perpétuels (AT1) dans le ROTE : ils ne sont pas
  isolables de façon fiable ; limite documentée.
- Pas de changement de la note de qualité (`engine/quality.py`) ni de la régression.

## 4. Exigences

- 4.1 Le snapshot de marché (P/E, forward P/E, P/S, P/B, dividende annuel, OCF) et le
  rendement TTM ne dépendent plus de l'ordre de chauffe des caches : ils sont présents dès
  que yfinance les fournit.
- 4.2 Le Résumé d'une financière n'affiche aucune métrique sans objet (marges industrielles,
  ROCE, ROIC, Dette nette/EBITDA, couverture d'intérêts, croissance du CA).
- 4.3 Les années du tableau des comptes sont dans le même ordre pour tous les schémas.
- 4.4 Le schéma financier porte : Revenus (PNB / revenu d'assurance), Charges
  d'exploitation, Coût du risque, Encours de crédits clients, Écarts d'acquisition et
  incorporels, Actions en circulation, BNPA dilué, CSM, Ratio CET1, Ratio Solvabilité II
  (sources), et Actif net tangible, Actif net tangible par action, ROTE, Coefficient
  d'exploitation, Coût du risque (pb), ROA, ROE (dérivés). Taxonomie dans `config.py`,
  source unique, exposée à l'import CSV.
- 4.5 Le profil d'une financière (banque, assureur, autre) est déduit de l'industrie, via une
  table de `config.py`, et pilote les lignes métier affichées.
- 4.6 Le Résumé d'une financière montre : P/TBV et P/E (Valorisation), ROTE (Rentabilité),
  une carte « Métier » (banque : coefficient d'exploitation, coût du risque en pb ;
  assureur : croissance de la CSM), CET1 ou Solvabilité II (Santé), croissance des Revenus
  et du BPA (Croissance). Une valeur absente s'affiche « -- », jamais inventée.
- 4.7 La calculatrice de prix juste d'une financière propose deux méthodes : PER (BPA) et
  P/TBV (actif net tangible par action), sans FCF. Elle expose un **P/TBV justifié**
  = (ROTE − g) / (coût du capital − g), calculé dans `engine/` ; coût du capital et
  croissance réglables (`config.SETTING_DEFS`, défauts 10 % et 2 %).
- 4.8 Le rendement aberrant d'ACA est expliqué : corrigé si la cause est dans Obole, sinon
  documenté comme limite de yfinance.

## 5. Critères d'acceptation

- [x] `GET /api/stock/ACA.PA` et `CS.PA` : P/E et P/B non nuls dans le Résumé.
- [x] Aucune ligne Marges/ROCE/ROIC/Dette nette/EBITDA/croissance du CA pour ACA et CS.
- [x] Tableau des comptes : années dans le même ordre pour ACA, CS et OR.
- [x] ACA : BPA, actif net tangible par action, P/TBV, ROTE, coefficient d'exploitation
      calculés depuis yfinance ; coût du risque « -- » tant que non saisi.
- [x] Calculatrice : méthodes PER et P/TBV pour ACA, P/TBV justifié affiché.
- [x] Un import CSV de « Ratio CET1 » pour ACA apparaît dans la carte Santé.
- [x] Les quatre portes de `coding-assertions.md` vertes, `npm test` vert, e2e vert,
      `pytest -m network` vert (Pernod `z = −3.81`).

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) reste verte : la régression n'est pas touchée.
- Seuils et constantes dans `config.py` uniquement ; aucun nombre magique côté JS.
- Bleu = bien, rouge = mal ; un ratio de solvabilité ou un coût du risque n'a de couleur
  que via `SUMMARY_COLORS`.
- Le schéma industriel et ses fiches restent identiques (hors correctif 4.1 et 4.3).

## 7. Jalons

- **J1** — Correctifs : snapshot de marché et rendement (4.1), métriques sans objet (4.2),
  ordre des années (4.3), rendement ACA (4.8).
- **J2** — Métriques et valorisation : taxonomie et profil (4.4, 4.5), Résumé (4.6),
  calculatrice (4.7), docs.

## 8. Note de reprise

- **J1 livré** : snapshot de marché et instantanés dividende construits à la requête
  depuis l'identité (`MODEL_VERSION` 9), lignes sans objet retirées du Résumé financier,
  années du tableau normalisées en décroissant, rendement TTM d'ACA documenté comme
  limite yfinance dans `data.md` §Dégradation (deux versements 2026 : 1,13 € + 0,57 €).
- **J2 livré** : taxonomie financière complète (`FINANCIAL_METRICS`, dérivés partagés
  `_derive`/recalcul manuel), profil banque/assureur (`models.financial_profile`), Résumé
  financier (Valorisation P/TBV, Rentabilité ROTE, carte Métier, Santé CET1/Solvabilité II,
  Croissance Revenus/BPA), calculatrice PER + P/TBV avec `justified_ptbv` et réglages
  « Financières ». `identity.financial_profile` est exposé ; `/api/meta` et
  `get_method_reference` portent `summary_colors`.
- Validation : portes hors réseau, `npm test`, e2e (`OBOLE_E2E_PORT=8049`), test réseau
  Pernod et preuve serveur ACA/CS sur 8049 avec base jetable. Coût du risque, encours,
  CSM, CET1 et Solvabilité II restent saisis/importés (jamais inventés depuis yfinance) ;
  ROTE moyen ouverture/clôture, ROE clôture (convention documentée) ; pas de retraitement
  AT1.
