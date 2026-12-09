# #40 — MCP : droite sur plusieurs fenêtres (table Markovitz serveur)

> **Statut :** en revue · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/mcp-regression-fenetres` · **Taille :** ~1 session
> **Fiche parente :** série « MCP investisseur » (#39 → #45)

> **Convention de traçabilité.** Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

La section Valorisation affiche la table « monde de Markovitz » (#33) : pour chaque fenêtre
(`Réf.`, 1A, 5A, 10A, 20A, MAX), σ de bande, z, pente, MM court/long et confiance `1 − R²`.
Elle est calculée **uniquement côté client** (`src/obole/web/valorisation.js::mkwStats`, l.1439),
sur la série décimée. Les fenêtres viennent de `config.MARKOWITZ_TABLE_WINDOWS = (1, 5, 10, 20, 0)`.

L'IA n'a aucun moyen de demander « la droite sur 5 ans contre 20 ans » : c'est pourtant la
question centrale d'un investisseur qui juge la robustesse d'une décote.

## 2. Objectif

Un outil `get_regression_windows(ticker, series)` qui renvoie la même table, calculée côté
serveur sur la **pleine résolution**, pour toutes les fenêtres de `MARKOWITZ_TABLE_WINDOWS` plus
la fenêtre de référence.

## 3. Non-objectifs

- Pas de changement du front ni de la table JS (la différence pleine résolution / décimée est
  assumée et documentée dans la docstring).
- Pas de nouvelle formule de régression : `fit_log_regression` uniquement.
- Pas de fenêtre arbitraire (c'est le rôle de #39 `get_price_chart`).

## 4. Exigences

- 4.1 Fonction pure `engine/regression.py::r_squared(prices, reg) -> float` (`1 − SS_res/SS_tot`
  sur les log-prix de la fenêtre, 0 si `SS_tot = 0`) — **ajout** uniquement, aucune fonction
  existante modifiée.
- 4.2 Cas d'usage `src/obole/services/regression_windows.py::regression_windows(ticker, series)`
  qui, pour chaque fenêtre :
  - `label` (`"Réf."`, `"1A"`, `"5A"`, `"10A"`, `"20A"`, `"MAX"`), `years` (`null` pour Réf.,
    `0` pour MAX), `start`, `end`, `n_points` ;
  - `sigma_pct` (σ en %, `(e^σ − 1)·100`), `z`, `slope_pct` (`(e^b − 1)·100`), `line_now`,
    `potential_5y_pct`, `potential_10y_pct`, `r2`, `confidence` (`1 − r2`) ;
  - `ma_short`, `ma_long` : dernières valeurs des MM sur la série pleine (identiques pour toutes
    les fenêtres, renvoyées une fois au niveau racine) ;
  - une fenêtre trop courte (< `config.REGRESSION_MIN_POINTS`) est **présente** avec
    `error: "historique insuffisant"` et des mesures `null` — jamais retirée en silence ;
  - fenêtre `Réf.` : `services.analysis.reference_window` (référence persistée sinon 20/30 ans),
    `ref_source: "watchlist" | "default"`.
- 4.3 `series: "raw" | "adjusted" = "raw"`.
- 4.4 Outil MCP `get_regression_windows` dans `src/obole/mcp/tools/regression.py`, lecture seule,
  docstring française qui explique comment lire la table (z stable d'une fenêtre à l'autre = décote
  robuste ; confiance élevée = droite peu explicative).

## 5. Critères d'acceptation

- [x] Test engine : `r_squared` = 1 sur une exponentielle pure, proche de 0 sur un bruit blanc
  autour d'une constante ; coïncide avec `numpy.corrcoef(t, ln p)²`.
- [x] Test service : sur une série synthétique de 25 ans, six lignes dans l'ordre Réf., 1A, 5A,
  10A, 20A, MAX ; `MAX.start` = premier point ; `1A.start` ≥ dernier point − 1 an ; z de chaque
  ligne = `distance_sigma(fit_log_regression(fenêtre), dernier cours)`.
- [x] Série de 3 ans : `10A`, `20A` valent le même début que MAX (règle `regression_window` :
  historique plus court = série entière) ; série courte (29 points) : lignes en `error`.
- [x] Test in-memory `Client(server)` : outil listé, payload < 5 Ko.
- [x] Portes `coding-assertions.md` « Before commit » vertes.
- [x] Preuve réelle sur `RI.PA` : la ligne `Réf.` en `raw` donne le même `z` que
  `watch.ref_stats.z` de `/api/stock/RI.PA` (à 0.05 près).

## 6. Invariants préservés

- Calibration Pernod verte (aucune formule modifiée ; `r_squared` est un ajout).
- `config.MARKOWITZ_TABLE_WINDOWS` reste la source unique des fenêtres.

## 7. Jalons

- **J1** — `r_squared` + service + tests.
- **J2** — outil MCP + tests + puce dans `aidd_docs/memory/api.md` §MCP.

## 8. Note de reprise

**État : implémenté, testé, PR brouillon ouverte — rien de fusionné.**

- **Livré.**
  - `engine/regression.py::r_squared` (ajout seul) : `1 − SS_res/SS_tot` sur les
    log-prix, même axe `_years_axis` et même filtre `> 0` que `fit_log_regression` ;
    `0.0` si `SS_tot = 0` ou série dégénérée.
  - `services/regression_windows.py` : `regression_windows(ticker, series)` — fenêtre
    de référence via `analysis.reference_window` (`ref_source` `watchlist`/`default`),
    puis `config.MARKOWITZ_TABLE_WINDOWS` dans l'ordre, sur la pleine résolution.
    MM lues via `serialize._moving_average` + `cache.get_settings`, au niveau racine.
    Une fenêtre < `REGRESSION_MIN_POINTS` reste présente avec `error` et mesures `null`.
  - `mcp/tools/regression.py::get_regression_windows` (lecture seule, enregistré dans
    `mcp/tools/__init__.py`), docstring qui explique la lecture (z stable = décote
    robuste, confiance élevée = droite peu explicative).
  - Tests : `tests/test_regression_windows.py` (engine + service, `analyze_ticker`
    monkeypatché, base temporaire) et `tests/test_mcp_regression_windows.py`
    (transport in-memory, outil listé, payload < 5 Ko).
  - Puce MCP dans `aidd_docs/memory/api.md`.

- **Nuance de borne.** La fiche dit « série de 30 points : lignes en `error` ».
  `REGRESSION_MIN_POINTS` vaut 30 et `fit_log_regression` n'échoue qu'en dessous :
  une série de **30 points exactement reste calculée**. Le test couvre donc 29
  points (erreur) et 30 points (calculée) pour verrouiller la borne réelle.
  En deçà du minimum **global**, `analyze_ticker` lève avant toute ligne : l'outil
  renvoie alors `ToolError` (« historique trop court »), pas six lignes vides.
  Le cas « fenêtre trop courte sur historique global suffisant » (3 ans pour 10A/20A)
  rend bien des lignes `error`.

- **Robustesse (revue).** `z` vaut `None` sur une série parfaitement plate
  (`σ = 0`) au lieu de diviser par zéro ; `r_squared` tolère le bruit de flottant
  sur `SS_tot`. L'outil est verrouillé en lecture seule par `test_mcp_read_only.py`
  (module `regression` + nom de l'outil).

- **Preuve réelle (RI.PA, série `raw`).** Ligne `Réf.` : `start = 2003-04-28`,
  `n_points = 6057`, `z = −2.7553` ; `watch.ref_stats.z` de `/api/stock/RI.PA`
  vaut `−2.7553` (écart négligeable, très en deçà de 0,05). Les six lignes sont
  présentes dans l'ordre Réf., 1A, 5A, 10A, 20A, MAX.

- **Portes.** ruff check, ruff format --check, mypy (engine/services/mcp/models) et
  pytest hors réseau : verts. Test réseau (calibration Pernod) : vert, non skippé.

- **Fenêtre `Réf.` : 20 ans par défaut.** La sélection passe par
  `services.analysis.reference_window`, donc **20 ans** (pas 30 : cette règle
  « financières » vit dans le miroir client `_mkwReferenceStart`). Une référence
  persistée prime ; une financière sans référence peut donc diverger du front,
  au-delà de la décimation — écart assumé, la source unique serveur restant
  `reference_window`.

- **Pour reprendre.** Aucun reste fonctionnel connu. Le front n'est pas touché
  (la table JS reste sur la série décimée ; écart assumé et documenté). Ticket #39
  (`get_price_chart`) n'était pas présent à l'implémentation : aucune dépendance.

