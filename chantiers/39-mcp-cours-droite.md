# #39 — MCP : cours et droite compacts (`get_price_chart`)

> **Statut :** à faire · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/mcp-cours-droite` · **Taille :** ~1 session
> **Fiche parente :** série « MCP investisseur » (#39 → #45)

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve. Ne
> jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Un investisseur qui passe par l'IA veut « voir le cours » et « voir la droite ». Aujourd'hui :

- `get_stock_analysis(view="summary")` (`src/obole/mcp/tools/stock.py`) **omet tout `chart`** :
  aucun cours historique, aucune droite.
- `view="full"` renvoie ~200 Ko (`chart` complet : 1 200 points × 18 séries, dont les séries de
  risque et de valorisation) — illisible pour une IA, et **sans la droite** : la régression et
  les bandes ±σ sont recalculées côté client (`web/charts.js::drawChart`, `thresholds.js::olsLog`).
- Le bloc `regression` du payload ne porte que `perf_annual_raw`, `start`, `end`, `n_points` :
  ni `a`, ni `b`, ni `σ`, ni le prix sur la droite.

Les briques serveur existent : `engine/regression.py` (`fit_log_regression`, `regression_bands`,
`distance_sigma`, `annualized_potential`), `engine/summary.py` (`regression_window`,
`window_since`), `services/serialize._downsample` et `_moving_average`,
`services/analysis.reference_window`.

## 2. Objectif

Un outil de lecture `get_price_chart` qui renvoie, en quelques kilo-octets, le cours décimé, la
droite d'Obole et ses bandes ±1σ/±2σ, les moyennes mobiles, et les statistiques de la droite sur
la fenêtre demandée. L'IA peut décrire le graphe héro sans le voir.

## 3. Non-objectifs

- Pas de nouvelle formule : on réutilise `fit_log_regression` / `regression_bands` tels quels.
- Pas d'image ni de rendu graphique côté serveur.
- Pas de modification de `get_stock_analysis`, ni du front, ni de `serialize.chart_payload`.
- Pas de ratio A/B ni d'indice (cotation simple uniquement ; un ticker d'indice Yahoo comme
  `^FCHI` marche s'il passe par `analyze_ticker`).

## 4. Exigences

- 4.1 Nouveau cas d'usage `src/obole/services/price_view.py`, fonction
  `price_chart(ticker, *, years, points, series, regression)` qui renvoie un `dict` sérialisable.
- 4.2 Paramètres :
  - `years: float | None = 10` — fenêtre affichée (dernières N années) ; `None` = tout l'historique.
  - `points: int = 60` — nombre de points renvoyés, borné à `[10, config.MCP_CHART_MAX_POINTS]`
    (nouvelle constante, 250) ; hors bornes → `ValueError` (pas de repli silencieux).
  - `series: "raw" | "adjusted" = "raw"` — `raw` = cours brut (valorisation), `adjusted` =
    dividendes réinvestis (performance).
  - `regression: "window" | "reference" | "full" = "window"` :
    - `window` : la droite est ajustée sur la fenêtre affichée (mode synchro du front) ;
    - `reference` : fenêtre de confiance (`services.analysis.reference_window` : référence
      persistée, sinon 20 ans / 30 ans financières) — règle « non synchronisée » ;
    - `full` : tout l'historique.
- 4.3 Sortie :
  - `ticker`, `name`, `currency`, `series`, `regression_mode`, `window: {start, end}` ;
  - `points: [{date, close, line, plus1, minus1, plus2, minus2, ma_short, ma_long}]` — décimés
    sur la fenêtre affichée, **dernier point toujours conservé** (même règle que `_downsample`) ;
    les valeurs de droite/bandes sont calculées sur la régression choisie, y compris pour des
    dates hors de sa fenêtre d'ajustement (extrapolation assumée, comme le graphe) ;
  - `regression: {start, end, n_points, a, b, sigma, slope_pct, line_now, z, potential_5y_pct,
    potential_10y_pct, r2}` — `slope_pct = (e^b − 1)·100`, `line_now` = prix sur la droite au
    dernier cours, `r2 = 1 − SS_res/SS_tot` sur les log-prix de la fenêtre d'ajustement ;
  - `last: {date, close}` ; `ma_windows: {short, long}` (lus de `cache.get_settings()`).
- 4.4 Les MM sont calculées sur la **série pleine résolution** puis échantillonnées (invariant
  `CLAUDE.md` : jamais sur la série décimée).
- 4.5 Outil MCP `get_price_chart` dans `src/obole/mcp/tools/chart.py`, enregistré dans
  `mcp/tools/__init__.py` (lecture : **pas** dans `WRITE_TOOLS`). Docstring française complète
  (elle est la doc lue par l'IA) : quand utiliser `raw` vs `adjusted`, les trois modes.
  Erreurs → `ToolError` lisible (ticker vide, introuvable, historique trop court, paramètre
  invalide).
- 4.6 Aucun seuil littéral dans `mcp/` (test structurel existant) : bornes dans `config.py`.

## 5. Critères d'acceptation

- [ ] `pytest tests/test_price_view.py` : sur une série synthétique `exp(a + b·t)` bruitée, `a`,
  `b`, `sigma` égalent `fit_log_regression` sur la même fenêtre ; `line_now` = `fitted_now` ;
  `z` = `distance_sigma` ; le dernier point renvoyé est le dernier cours ; `len(points) ≤ points`.
- [ ] Les trois modes `window` / `reference` / `full` donnent des `regression.start` différents
  et attendus sur une série de 35 ans ; `reference` avec une référence persistée l'utilise.
- [ ] `points` hors bornes, `series` ou `regression` inconnus → `ToolError`.
- [ ] Test via `Client(server)` in-memory : l'outil est listé et appelable, payload < 20 Ko pour
  `points=60`.
- [ ] Mode lecture seule : l'outil reste visible.
- [ ] `ruff`, `ruff format --check`, `mypy` (périmètre `CLAUDE.md`), `pytest -m "not network"` verts.
- [ ] Preuve réelle : `get_price_chart("RI.PA", regression="reference")` renvoie un `z`
  cohérent avec `watch.ref_stats.z` de `/api/stock/RI.PA` (même fenêtre, à 0.05 près).

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) reste verte : aucune formule touchée.
- Couches : `mcp → services → engine/data` ; l'outil n'importe ni `api/` ni `web/`.
- MM précalculées sur pleine résolution.

## 7. Jalons

- **J1** — service `price_view.price_chart` + tests unitaires.
- **J2** — outil MCP + tests in-memory + doc (`aidd_docs/memory/api.md` §MCP, une puce).

## 8. Note de reprise

**Fait (branche `feat/mcp-cours-droite`) :**

- `src/obole/services/price_view.py` : `price_chart` (modes `window` / `reference` /
  `full`, `raw` / `adjusted`, décimation `_downsample` + dernier point conservé,
  MM sur la série pleine puis `reindex`, `r2` calculé localement, arrondis).
- `config.MCP_CHART_MIN_POINTS` / `MCP_CHART_MAX_POINTS` (10 / 250).
- `src/obole/mcp/tools/chart.py` : `get_price_chart` (lecture seule, hors
  `WRITE_TOOLS`), enregistré dans `mcp/tools/__init__.py`.
- Tests : `tests/test_price_view.py` (synthétique, `analyze_ticker` monkeypatché)
  et `tests/test_mcp_chart.py` (in-memory, payload < 20 Ko, lecture seule).
- Doc : puce #39 dans `aidd_docs/memory/api.md` §MCP.

**Portes (toutes vertes) :** `ruff check`, `ruff format --check`, `mypy` (périmètre
`CLAUDE.md`), `pytest -m "not network"` (1402 passed, 1 skipped).

**Preuve réelle :** `price_chart("RI.PA", regression="reference")` sur le cache
réel → fenêtre persistée depuis 2003-04-28, `z = -2.755`, payload 11 092 octets
(60 points) ; `/api/stock/RI.PA` → `watch.ref_stats.z = -2.7553` (écart ≈ 0.0003,
≤ 0.05). Comptes de points exacts : 10 → 10, 60 → 60, 250 → 250.

**Corrections après revue indépendante :** `_decimate` rend désormais EXACTEMENT
`points` points (l'ancien double pas en rendait la moitié) ; mode `reference`
applique la fenêtre 30 ans d'une financière sans référence persistée ; `z`/`r2`
valent `None` sur une série numériquement plate ; la docstring de l'outil donne
les bornes 10–250 ; tests ajustés (compte exact, R² recalculé, ajustée non
proportionnelle, financière 30 ans, série plate).

**Reste à faire :** revue indépendante puis PR en brouillon (orchestrateur).
Aucun code de `engine/regression.py` ni `serialize.py` modifié.

