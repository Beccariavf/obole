# #41 — MCP : fiche résumée complète (multiples, risque, droite)

> **Statut :** en revue (PR draft) · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/mcp-fiche-resumee` · **Taille :** ~1 session
> **Fiche parente :** série « MCP investisseur » (#39 → #45)

> **Convention de traçabilité.** Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

`get_stock_analysis(view="summary")` est la porte d'entrée de l'IA. Mesuré sur `RI.PA`
à l'ouverture du chantier : le payload sans `chart` fait ~35 Ko, mais il **perd des
informations qui ne vivent que dans `chart`** :

- les **multiples de valorisation continus** (`p_fcf`, `p_s`, `p_b`, `div_yield`, `sh_yield`,
  `fcf_ps`, `sales_ps`, `book_ps` : séries de `serialize.chart_payload`, l.236-247) — l'IA ne
  connaît ni le P/FCF actuel ni sa position historique ;
- l'**instantané de risque** `chart.risk.now` (chute depuis le plus haut, volatilité et son
  percentile, 12-1 titre et CAC 40, #33) ;
- la **droite** : le bloc `regression` (`analysis_to_dict`) ne porte que `perf_annual_raw`,
  `start`, `end`, `n_points` — ni `a`, `b`, `σ`, ni prix sur la droite, ni bandes.

## 2. Objectif

En `summary`, la fiche porte tout ce qu'un investisseur lit sur la page, sans série temporelle :
multiples actuels **et leur position dans l'historique**, risque du jour, droite brute et ajustée
avec bandes du jour.

## 3. Non-objectifs

- `view="full"` et la route `/api/stock` ne changent pas de forme (on **ajoute** des clés, on
  n'en retire aucune) — le front ne lit pas les nouvelles clés.
- Pas de nouveau calcul de multiple : on lit les séries pleine résolution déjà produites
  (`fundamentals.valuation_series`, `dividend_yield`, `shareholder_yield`).
- Pas de verdict ni de libellé « cher / pas cher » inventé : percentiles factuels seulement.

## 4. Exigences

- 4.1 Nouveau bloc racine `market` (présent en `summary` **et** en `full`), calculé dans
  `services/serialize.py` à partir des séries **pleine résolution** :
  `{ "<clé>": {"now", "median_10y", "min_10y", "max_10y", "percentile_10y", "as_of"} }` pour
  chaque série disponible parmi `p_fcf`, `p_s`, `p_b`, `div_yield`, `sh_yield`. Fenêtre de
  10 ans via une constante `config.MARKET_STATS_YEARS = 10`. `percentile_10y` = part des valeurs
  de la fenêtre ≤ valeur actuelle (0-100). Série absente → clé absente ; valeurs non finies ignorées.
- 4.2 Nouveau bloc racine `risk_now` = `chart.risk.now` (mêmes sept scalaires), présent dans les
  deux vues ; le calcul existant est réutilisé, pas dupliqué (extraire si besoin un helper
  appelé par `_risk_payload` et par le résumé). Le benchmark `^FCHI` reste fourni par le cas
  d'usage : `stock.py` passe désormais `benchmark` aussi en `summary`.
- 4.3 Bloc `regression` enrichi (ajout de clés) : `raw` et `adjusted`, chacun
  `{a, b, sigma, start, end, n_points, line_now, plus1, minus1, plus2, minus2, slope_pct}` (bandes
  au dernier cours) ; les clés existantes restent.
- 4.4 La docstring de `get_stock_analysis` décrit `market`, `risk_now` et le bloc `regression`
  enrichi.
- 4.5 `fundamentals.manual_entries` (5 Ko de saisies brutes) est **omis en summary** (gardé en
  full) ; `manual_years` reste.

## 5. Critères d'acceptation

- [x] Tests unitaires `serialize` : `market.p_fcf.percentile_10y` correct sur une série
  synthétique ; une série absente n'apparaît pas ; `NaN`/`inf` ignorés.
- [x] `risk_now` en summary == `chart.risk.now` en full (même analyse).
- [x] `regression.raw.line_now` == `fitted_now` de `reg_raw` ; bandes = `line_now·e^{±kσ}`.
- [x] Parité route : `/api/stock/<t>` contient toutes les clés d'avant (test de non-régression des
  clés) ; Vitest `cd web-tests && npm test` vert.
- [x] Payload summary `RI.PA` ≤ 35 Ko (mesure dans le compte rendu).
- [x] Portes `coding-assertions.md` « Before commit » + `pytest -m network` (fiche touchée).

## 6. Invariants préservés

- Calibration Pernod verte ; `analysis.py` non modifié dans ses formules.
- `serialize` reste partagé API ↔ MCP ; aucune logique de présentation dans `api/`.
- Deux séries : `raw` valorisation, `adjusted` performance — jamais confondues.

## 7. Jalons

- **J1** — `market` + `risk_now` + tests.
- **J2** — `regression` enrichi + omission `manual_entries` en summary + docstring + doc
  `aidd_docs/memory/api.md` §Contracts.

## 8. Note de reprise

**Fait.** `services/serialize.py` porte `_market_stats` (fenêtre en années,
`config.MARKET_STATS_YEARS = 10`), `_market_payload` (séries **pleine résolution**,
série absente → clé absente, `NaN`/`inf` ignorés), `_risk_now` (chemin unique de
l'instantané, consommé par `chart.risk` **et** `risk_now`) et `_regression_block`
(`raw`/`adjusted` avec `line_now`, bandes `line_now·e^{±kσ}`, `slope_pct`). Les clés
historiques de `regression` restent ; `fundamentals.manual_entries` n'est omis qu'en
`include_chart=False`. `mcp/tools/stock.py` passe désormais `benchmark` aussi en
`summary` et documente les trois blocs. Doc : `aidd_docs/memory/api.md` §Contracts.

**Mesure réelle (`RI.PA`, `view="summary"`)** : `market` renseigné sur les cinq
multiples (`p_fcf.now` 15,40 / centile 7,6 ; `div_yield` centile 92,3), `risk_now`
égal à `chart.risk.now` du `full`, `regression.raw.line_now` 181,83 (bandes
248,63 / 132,98), payload summary **23 842 octets** (`len(json.dumps(payload))`,
séparateurs par défaut) — plafond 35 000.

**Tests.** `tests/test_serialize_market.py` (sans réseau) et un cas MCP de bout en
bout dans `tests/test_mcp_tools.py` ; la parité outil ↔ API en `summary` écarte
`chart` **et** `manual_entries`. `chart` garde exactement ses clés en `full`.

**Reste à faire.** Rien côté code ; la PR draft attend la revue humaine. Ne pas
fusionner depuis la session.
