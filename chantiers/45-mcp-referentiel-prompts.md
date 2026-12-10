# #45 — MCP : référentiel de la méthode et prompts mis à jour

> **Statut :** en cours · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/mcp-referentiel` · **Taille :** ~½ session
> **Fiche parente :** série « MCP investisseur » (#39 → #45) — **dépend de #39 à #44**

> **Convention de traçabilité.** Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

L'IA reçoit des libellés (« Très décoté », « Haussière »…) et des nombres, mais pas leur grille :
les seuils vivent dans `config.py` et ne sont exposés qu'au front via `GET /api/meta`
(`api/app.py::get_meta`). Elle ne peut donc pas expliquer « pourquoi −1,8 σ est “Décoté” » ni
savoir à quel z on change de libellé. Les trois prompts (#38, `mcp/prompts.py`) ne connaissent
pas les outils ajoutés par #39 → #44.

## 2. Objectif

Un outil `get_method_reference()` qui expose la grille de lecture de la méthode, et des prompts qui
orchestrent toute la surface MCP d'un investisseur.

## 3. Non-objectifs

- Aucun seuil dupliqué : tout est lu de `config.py`.
- Pas de nouveau prompt au-delà d'un éventuel `point_marche` (voir 4.3) ; pas d'appel LLM.

## 4. Exigences

- 4.1 Extraire la construction du payload de `/api/meta` dans `services/` (ex. `services/meta.py`)
  si elle n'y est pas, appelée par la route **et** l'outil ; la route renvoie exactement le même
  JSON qu'avant (test de non-régression).
- 4.2 Outil `get_method_reference()` (lecture) : sous-ensemble utile à l'IA — labels et seuils
  (`distance_sigma`, écart-type, perf, potentiel, qualité, β, ρ), polarité, seuils de ratios,
  fenêtres de régression (20/30 ans), horizons de potentiel, fenêtres MM réglées, fenêtres
  Markovitz — plus un **glossaire** court (droite d'Obole, distance σ, `raw`/`adjusted`, potentiel,
  marge de sécurité, tier) tiré de `aidd_docs/memory/project-brief.md` (texte dans le module, pas
  de lecture de fichier à l'exécution).
- 4.3 Prompts `mcp/prompts.py` :
  - `nouveau_titre` : enchaîne `get_stock_analysis` (lire `market`, `risk_now`, `regression`),
    `get_price_chart`, `get_regression_windows` (robustesse de la décote), puis thèse et tier ;
  - `arbitrage` : ajoute `measure_between` sur une période commune ;
  - `revue_hebdo` : ajoute `refresh_ticker` en tête pour les titres suivis si le cache est vieux,
    et `list_events` pour les annotations récentes ;
  - le test existant (chaque outil cité est enregistré) couvre les nouveaux noms.
- 4.4 Documentation : `aidd_docs/memory/api.md` §MCP liste la surface complète par famille ;
  `README.md` §« Le MCP » idem (une ligne par outil) ; `CHANTIERS.md` à jour (#39 → #45).

## 5. Critères d'acceptation

- [x] `/api/meta` inchangé (comparaison JSON avant/après dans un test).
- [x] `get_method_reference` : test qui vérifie que chaque seuil renvoyé égale la constante de
  `config.py` correspondante.
- [x] `test_mcp_prompts.py` vert avec les nouveaux outils cités.
- [x] `tests/test_doc_coherence.py` et `tests/test_aidd_memory.py` verts
  (ces derniers hors deux échecs dus aux modifications utilisateur non
  committées de l'index mémoire, laissées hors périmètre — voir §8).
- [x] Portes « Before push » (dont `npm test`) vertes.

## 6. Invariants préservés

- `config.py` source unique ; aucun seuil littéral dans `mcp/`.
- Calibration Pernod verte.

## 7. Jalons

- **J1** — `services/meta.py` + outil + tests. **J2** — prompts + docs.

## 8. Note de reprise

**Fait — PR en brouillon (branche `feat/mcp-referentiel`).**

- `services/meta.meta_payload()` : payload de `/api/meta` extrait de la route,
  JSON identique (capture avant extraction comparée : égal), clés de premier
  niveau figées par test. `services/meta.ma_windows()` lit les fenêtres MM
  réglées (`cache.get_settings`).
- Outil de lecture `get_method_reference` (`mcp/tools/reference.py`) : labels
  (dont qualité) et polarité, seuils de ratios, fenêtres de régression,
  horizons, fenêtres Markovitz, fenêtres MM, glossaire français des termes de la
  méthode. Test : chaque valeur égale la constante `config.py` ; outil hors
  `WRITE_TOOLS`, présent en mode lecture seule.
- Prompts #38 mis à jour : invitation à `get_method_reference` en tête ;
  `nouveau_titre` enchaîne fiche résumée (market, risk_now, regression), graphe
  compact et fenêtres de régression ; `arbitrage` mesure les deux titres sur une
  période commune ; `revue_hebdo` rafraîchit (`refresh_ticker` sur cache périmé)
  et lit `list_events` par titre.
- Docs : `api.md` §MCP et `README.md` §« Le MCP » listent la surface complète
  (une ligne par outil, lecture/écriture) ; `CHANTIERS.md` indexe #39 → #45 ;
  fiches #39 → #44 passées à fait.

**Preuve réelle.** `get_method_reference()` → clés `labels, label_polarity,
ratio_thresholds, reg_years_default, reg_years_financial, potential_horizons,
markowitz, ma_windows, glossary` ; 3 753 octets. `/api/meta` du serveur de
`main` renvoie la même forme (`labels = [[seuil, libellé], …]`, `null` en
dernière borne).

**Portes.** `ruff check`, `ruff format --check`, `mypy`, suite backend hors
réseau et `web-tests npm test` vertes. Deux échecs `tests/test_aidd_memory.py`
subsistent UNIQUEMENT du fait des modifications utilisateur non committées de
`CLAUDE.md` et `aidd_docs/memory/README.md` (index reformaté sans backticks),
laissées intactes ; aucun autre échec.

**Reste.** Revue humaine de la PR brouillon ; ne jamais fusionner depuis la
session.
