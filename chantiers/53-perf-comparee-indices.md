# #53 — Performance comparée des indices d'une catégorie

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche (historique) :** `feat/perf-comparee-indices` · **Taille :** ~1 session

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

L'espace « Mes indices » montre, par catégorie (carte `.idx-cat` de `src/obole/web/index.html`),
un tableau Position σ / Pente / Tendance alimenté par `GET /api/indices/summary`
(`services/analysis.summarize_index`). Il dit où chaque indice se situe face à sa droite, mais pas
**comment les indices de la catégorie ont évolué les uns face aux autres** sur une période donnée.
La référence visuelle de l'utilisateur est un graphe « Sector Performance » (11 lignes en base 100,
tableau 1Y / 3Y / 5Y coloré en vert), à adapter à la charte d'Obole (bleu = bien, rouge = mal,
jamais de vert). Brief approuvé : `aidd_docs/tasks/2026_12/2026_12_19_perf-comparee-indices/brainstorm.md`.

Les séries de panier (total-return, equal-weight) sont déjà construites et cachées par
`services/analysis._basket_series` (clé `INDEX:<id>/basket`). Les benchmarks du portefeuille
(`config.PORTFOLIO_BENCHMARKS`) sont tous des ETF capitalisants : le CAC 40 y est `CACC.PA`
(Amundi CAC 40 UCITS ETF Acc), comparable aux paniers dividendes réinvestis — contrairement à
`^FCHI` (indice de prix).

## 2. Objectif

Sous le tableau de chaque catégorie, un bloc repliable (fermé par défaut) superpose les indices de
la catégorie et le CAC 40 en base 100 sur une période réglable, avec un tableau de performance
annualisée 1A / 3A / 5A + Période coloré par écart à la médiane de la catégorie.

## 3. Non-objectifs

- Aucun outil MCP.
- Aucune mémorisation (ni ouverture ni période) : fermé et sur la période par défaut à chaque visite.
- Aucune nouvelle source de données ; aucun changement de la construction des paniers ni de la
  régression.
- Pas de comparaison entre catégories.

## 4. Exigences

- 4.1 Le bloc est sous le tableau de chaque catégorie, **fermé par défaut** ; ses données ne sont
  chargées qu'à la première ouverture (une requête par catégorie), jamais au chargement de la liste.
- 4.2 Route `GET /api/indices/categories/{id}/performance` (404 si catégorie inconnue), logique dans
  `services/`, calcul pur dans `engine/`.
- 4.3 Base 100 au **début commun** : première date où tous les indices de la catégorie existent ;
  une période demandée plus tôt est rognée et un message le signale.
- 4.4 Lignes en encre douce fine ; survol ou clic d'une ligne ou de son nom de légende la met en
  avant (`--accent`, plus épaisse) ; une seule mise en avant à la fois. CAC 40 en pointillé encre.
- 4.5 Info-bulle : à la date survolée, la valeur base 100 de chaque indice et du CAC 40.
- 4.6 Dates modifiables : puces 1A / 3A / 5A / 10A / MAX et deux champs date début / fin ; défaut 5A.
- 4.7 Tableau : CAGR 1A / 3A / 5A au dernier cours (pleine résolution, serveur), colonne
  « Période » (plage du graphe, client), « — » si l'historique commun ne couvre pas l'horizon.
- 4.8 Couleur : bleu si l'indice fait mieux que la médiane de la catégorie, rouge sinon, trois
  intensités selon l'écart (seuils dans `config.py`). CAC 40 exclu de la médiane et neutre. Aucun
  vert, aucune couleur littérale hors `:root`.
- 4.9 Catégorie d'un seul indice : bloc affiché (indice face au CAC 40), tableau sans couleur.
- 4.10 Constantes (horizons, puces, défaut, seuils d'intensité, ticker benchmark, points max) dans
  `config.py`, exposées par `/api/meta` (bloc `index_perf`) ; aucun littéral côté JS.
- 4.11 Un indice en erreur ou un benchmark indisponible n'empêche pas le reste du bloc.

## 5. Critères d'acceptation

- [x] Tests pytest hors réseau : CAGR, début commun, médiane et écart, catégorie d'un indice,
  indice en erreur, benchmark absent, route 404.
- [x] Tests Vitest du module front (rebasage, CAGR de période, classe d'intensité, rognage).
- [x] Portes `coding-assertions.md` vertes (ruff, format, mypy, pytest, `npm test`, e2e existants).
- [x] Vérifié dans le navigateur sur la catégorie France : fermé par défaut, ouverture, puces,
  dates, mise en avant, info-bulle, tableau coloré.
- [x] `api.md`, `design.md`, `codebase-map.md` et `CHANTIERS.md` à jour.

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) reste verte : aucune régression touchée.
- Couches `web → api → services → engine → data` ; seuils à source unique `config.py` → `/api/meta`.
- Charte : bleu = bien, rouge = mal, jamais de vert ; jetons de `:root` seulement.

## 7. Jalons

- **J1** — Engine + service + route + `/api/meta` + tests pytest.
- **J2** — Front (bloc repliable, graphe, tableau) + Vitest + docs.
- **J3** — Maquette C : palette catégorielle `--series-1…10`, étiquettes en bout
  de ligne empilées, mise en avant par étiquettes seulement, trait/points et
  info-bulle HTML au survol du graphe, pastilles du tableau ; Vitest + preuve
  navigateur.

## 8. Note de reprise

Plan délégué à OpenCode (orchestration Claude) le 2026-12-19, branche `feat/perf-comparee-indices`.
J1 (config, moteur `engine/index_perf.py`, service, route, `/api/meta`, tests pytest) et J2
(front `index-perf.js`, bloc repliable, graphe, tableau, Vitest, docs) livrés et fusionnés sur `main`
après CI verte (backend, frontend, e2e). Aucun outil MCP, aucun `localStorage`, aucune donnée utilisateur touchée.
J3 (maquette C : couleurs, étiquettes en bout de ligne, info-bulle à points, mise en avant par
étiquettes seulement, pastilles du tableau) livré sur la branche `feat/perf-indices-maquette-c`
en PR brouillon, sans changement back-end hors `config.COLOR_SERIES`.
