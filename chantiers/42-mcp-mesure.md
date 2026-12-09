# #42 — MCP : mesure entre deux dates (`measure_between`)

> **Statut :** à faire · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/mcp-mesure` · **Taille :** ~½ session
> **Fiche parente :** série « MCP investisseur » (#39 → #45)

> **Convention de traçabilité.** Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

La règle de mesure (#35) répond, sur le graphe héro, à « combien a fait ce titre entre A et B ? »
(variation, CAGR, positions σ, hausse de retour sur une chute). Elle est **100 % client**
(`web/measure.js`). Un investisseur qui demande à l'IA « combien a perdu Pernod depuis son
plus haut de 2022 ? » ou « quel CAGR depuis 2010 dividendes réinvestis ? » n'a pas d'outil.

## 2. Objectif

Un outil de lecture `measure_between(ticker, start, end, series)` qui renvoie les mesures de la
règle, plus le pire repli et la hausse nécessaire pour revenir au départ sur une chute.

## 3. Non-objectifs

- Pas de modification de `measure.js` ni du front.
- Pas de comparaison entre deux titres (le ratio A/B existe déjà).

## 4. Exigences

- 4.1 Fonction pure `src/obole/engine/measure.py::measure(prices, start, end) -> dict` :
  - dates effectives = premier cours ≥ `start`, dernier cours ≤ `end` (ancrage sur les séances) ;
  - `start_price`, `end_price`, `change_pct`, `years` (jours/365.25), `cagr_pct` (**`None` si
    `years < 1`**, comme la règle #35), `max_drawdown_pct` (pire repli pic→creux dans l'intervalle,
    avec `peak_date`, `trough_date`), `recovery_needed_pct` (hausse nécessaire pour revenir au
    prix de départ quand `change_pct < 0`, sinon `None`), `high`, `low` et leurs dates.
- 4.2 Cas d'usage dans `services/` (module existant le plus proche ou nouveau `services/measure.py`) :
  charge les prix via le cache, choisit `raw` ou `adjusted`, ajoute les positions σ de A et de B
  sur la droite de la fenêtre de référence (`services.analysis.reference_window` + `fit_log_regression`
  + `distance_sigma` sur le prix de chaque borne : `z_start`, `z_end`).
- 4.3 Paramètres : `start`, `end` au format `AAAA-MM-JJ` ; `end` optionnel (= dernier cours) ;
  `series: "raw" | "adjusted" = "adjusted"` (la performance se lit en total-return — rappel dans
  la docstring) ; `start ≥ end` ou date hors historique → `ToolError` lisible.
- 4.4 Outil MCP `measure_between` dans `src/obole/mcp/tools/measure.py`, lecture seule.

## 5. Critères d'acceptation

- [x] Tests engine : série croissante → `max_drawdown_pct = 0` ; V (100 → 50 → 100) →
  `max_drawdown_pct = −50`, `recovery_needed_pct = None`, `change_pct = 0` ; chute 100 → 80 →
  `recovery_needed_pct = 25` ; intervalle de 6 mois → `cagr_pct is None`.
- [x] Dates tombant un week-end ancrées sur la séance suivante / précédente.
- [x] Erreurs : date mal formée, `start ≥ end`, intervalle vide → `ToolError`.
- [x] Test in-memory `Client(server)` : outil listé et appelable.
- [x] Portes « Before commit » vertes ; `engine/` sans I/O (test structurel existant).

## 6. Invariants préservés

- Calibration Pernod verte ; `engine/` reste pur.
- Couleur/sémantique : aucune (outil texte).

## 7. Jalons

- **J1** — engine + tests. **J2** — service + outil + doc (`aidd_docs/memory/api.md` §MCP).

## 8. Note de reprise

J1–J2 exécutés sur `feat/mcp-mesure` : `engine/measure.py` (pur, séances ancrées),
`services/measure.py` (série choisie, `end` par défaut, positions σ sur les cours bruts
de la fenêtre de référence — extrapolation signalée par `z_note`), outil MCP de lecture
`measure_between` enregistré, tests moteur/service et in-memory, documentation
`api.md` §MCP. Portes lint, format, types et tests vertes.

Preuve réelle `RI.PA` : 2022-01-03 → 2026-12-09 (total-return) −57,21 %, CAGR −15,81 %,
pire repli −68,87 % ; 2010-01-04 → 2020-01-02 (brut) +163,60 %, CAGR +10,19 %, pire
repli −24,70 %.

Reste : revue humaine de la PR brouillon ; ne jamais fusionner sans elle.

