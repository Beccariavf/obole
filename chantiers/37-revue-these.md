# #37 — Revue de thèse confrontée aux données (`review_thesis`)

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/revue-these` · **Taille :** ~½ session

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Les thèses (#21, table `theses` avec `created_at`/`updated_at`) et les points de contrôle
(#21.1, table `checkpoints`) existent et sont pilotables par MCP (`write_thesis`, `save_thesis`,
`list_checkpoints`, `update_checkpoint`). Rien ne **confronte** pourtant une thèse aux chiffres
venus ensuite : une thèse écrite il y a 18 mois n'est jamais relue contre l'évolution de sa
valorisation. Le principal risque d'un investisseur long terme, le biais de confirmation, n'est
pas traité.

`write_thesis` (`services/thesis.py`) a déjà le bon modèle : un **prompt structuré** et ses
données, que l'IA cliente déroule (aucun appel LLM serveur, `PRD.md` §12.4).

## 2. Objectif

Un outil MCP `review_thesis(ticker)` qui donne à l'IA la thèse, les points ouverts, les
métriques actuelles **et leur évolution depuis la dernière révision de la thèse** (#36), pour
qu'elle rende un verdict par point et mette le suivi à jour.

## 3. Non-objectifs

- Aucun appel LLM côté serveur ; aucune écriture faite par `review_thesis` elle-même.
- Aucune UI : la revue apparaît dans la thèse parce que l'IA l'y ajoute via `save_thesis`.
- Aucun nouveau schéma.

## 4. Exigences

- 4.1 `services/thesis.py::review_thesis(ticker)` renvoie `{"prompt", "data", "warnings"}`, comme
  `write_thesis` : `ThesisNotFound` sans thèse, validation du ticker identique.
- 4.2 Le prompt contient : la thèse (markdown), les points de contrôle **ouverts** avec leur
  `id`, les métriques actuelles (réutiliser `_render_metrics`) et les changements depuis
  `updated_at` de la thèse via `services.changes.changes_for_ticker` (#36). `updated_at`
  est un epoch `REAL` : le convertir en jour ISO
  (`datetime.fromtimestamp(...).date().isoformat()`), granularité journalière assumée. Sans
  historique, il le dit explicitement : jamais de chiffre inventé.
- 4.3 Le prompt impose une sortie : pour chaque point, un verdict **tenu / en dérive / invalidé**
  argumenté par un chiffre cité, puis les gestes outillés (`update_checkpoint` pour clore,
  `add_checkpoint` pour un nouveau point, `save_thesis` pour ajouter en fin de document une
  section `## Revue du AAAA-MM-JJ`, sans réécrire le reste).
- 4.4 Outil MCP `review_thesis` dans `mcp/tools/thesis.py`, en **lecture** (absent de
  `WRITE_TOOLS`).
- 4.5 Le prompt MCP `revue_hebdo` (#38) est enrichi : il commence par `get_changes_since` sur
  7 jours, puis propose `review_thesis` pour chaque titre qui a un événement et une thèse.

## 5. Critères d'acceptation

- [x] `review_thesis` sur un titre sans thèse → `ToolError` lisible.
- [x] Sur des photos synthétiques, le prompt cite les événements de #36 et les `id` des points
      ouverts (test pur, données yfinance simulées comme dans `tests/test_thesis.py`).
- [x] Sans photo, le prompt contient la mention « aucun historique ».
- [x] Le test de #38 « tout outil cité par un prompt existe » reste vert avec `revue_hebdo`
      enrichi.
- [x] Tests hors réseau, `ruff check .` et `mypy` verts.

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) n'est pas touchée.
- `write_thesis` et `save_thesis` gardent leur contrat.
- Le MCP ne définit jamais la référence ni le prix juste (#25).

## 7. Jalons

- **J1** — Service + tests.
- **J2** — Outil MCP + enrichissement de `revue_hebdo` + docs.

## 8. Note de reprise

Livré avec #36 (journal) et #38 (prompts) fusionnés. La revue part du jour de
`updated_at` de la thèse ; une thèse révisée aujourd'hui compare la dernière photo
du jour à elle-même (aucun franchissement), ce qui est le comportement voulu. Aucun
schéma, aucune route REST, `engine/` intact : impact Pernod 🟢, test réseau non requis.
