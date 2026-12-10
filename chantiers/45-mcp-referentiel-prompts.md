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

- [ ] `/api/meta` inchangé (comparaison JSON avant/après dans un test).
- [ ] `get_method_reference` : test qui vérifie que chaque seuil renvoyé égale la constante de
  `config.py` correspondante.
- [ ] `test_mcp_prompts.py` vert avec les nouveaux outils cités.
- [ ] `tests/test_doc_coherence.py` et `tests/test_aidd_memory.py` verts.
- [ ] Portes « Before push » (dont `npm test`) vertes.

## 6. Invariants préservés

- `config.py` source unique ; aucun seuil littéral dans `mcp/`.
- Calibration Pernod verte.

## 7. Jalons

- **J1** — `services/meta.py` + outil + tests. **J2** — prompts + docs.

## 8. Note de reprise

_(vide — chantier non commencé)_
