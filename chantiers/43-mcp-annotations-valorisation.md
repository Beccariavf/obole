# #43 — MCP : annotations, prix juste enregistré, rafraîchissement

> **Statut :** à faire · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/mcp-annotations` · **Taille :** ~1 session
> **Fiche parente :** série « MCP investisseur » (#39 → #45)

> **Convention de traçabilité.** Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Trois gestes de l'application n'ont pas d'équivalent MCP :

- **Événements** (annotations datées des graphes) : routes `GET/POST/PUT/DELETE /api/events…`
  (`api/app.py` l.310-380), données `data/events.py` (`list_events`, `add_event`,
  `delete_event`). Un investisseur veut que l'IA note « 12/02/2025 — annonce de cession ».
- **Prix juste enregistré** : `GET /api/valuation/{ticker}` → `cache.get_valuation_settings`.
  L'IA voit `valuation_calc.saved` dans la fiche complète, mais n'a pas d'outil direct pour
  lire les hypothèses enregistrées. L'**écriture reste humaine** (décision #25 : le MCP ne
  définit jamais le prix juste ni la référence).
- **Rafraîchir** un titre : `POST /api/refresh/{ticker}` → `yahoo.refresh` ; sans lui, l'IA ne
  peut que lire un cache vieux d'un jour.

## 2. Objectif

L'IA peut lire et poser des annotations datées sur un titre, un ratio ou un indice, lire le prix
juste enregistré, et forcer la relecture des données d'un titre.

## 3. Non-objectifs

- **Aucune écriture du prix juste ni de la référence de confiance** via MCP (invariant #25).
- Pas de modification d'événement (création + suppression suffisent ; l'édition reste au front).
- Pas de purge globale du cache.

## 4. Exigences

- 4.1 Outils `list_events(kind, ref)`, `add_event(kind, ref, date, label, description=None)`,
  `delete_event(event_id)` dans `src/obole/mcp/tools/events.py`. `kind ∈ {"stock", "ratio",
  "index"}` ; pour un ratio, `ref` au format `"A/B"` (même normalisation que la route : lire
  `_event_ref` de `api/app.py` et **déplacer** la normalisation dans `services/` — nouveau
  `services/events.py` — appelé par la route ET l'outil ; la route garde son comportement).
- 4.2 `add_event`, `delete_event` ajoutés à `WRITE_TOOLS` (snapshot avant écriture, masqués en
  lecture seule). Date `AAAA-MM-JJ` validée ; label vide refusé.
- 4.3 Outil `get_saved_valuation(ticker)` (lecture) : renvoie les paramètres enregistrés et le
  prix juste, ou `{"saved": null}` ; la docstring dit explicitement que l'IA ne peut pas l'écrire
  et que l'utilisateur le règle dans la section Valorisation.
- 4.4 Outil `refresh_ticker(ticker)` : purge le cache du titre puis relance `analyze_ticker`
  et renvoie `{ticker, last_price, last_date}`. Il ne touche qu'au cache (donnée dérivée) : **pas**
  dans `WRITE_TOOLS`, pas de snapshot, disponible en lecture seule — justifier en commentaire.

## 5. Critères d'acceptation

- [ ] Tests : création → liste → suppression d'un événement stock et d'un événement ratio
  (`"CW8.PA/RI.PA"`) sur une base jetable (`OBOLE_CACHE_DB`) ; date invalide → `ToolError`.
- [ ] La route `/api/events` garde ses réponses (tests API existants verts).
- [ ] `test_mcp_read_only.py` : `add_event`/`delete_event` masqués, `list_events`,
  `get_saved_valuation`, `refresh_ticker` visibles.
- [ ] `get_saved_valuation` sans réglage → `{"saved": null}`.
- [ ] `refresh_ticker` testé avec `yahoo` monkeypatché (aucun réseau).
- [ ] Portes « Before commit » vertes.

## 6. Invariants préservés

- Calibration Pernod verte.
- Le MCP n'écrit ni la référence ni le prix juste.
- Chaque écriture de données utilisateur pilotée par l'IA copie la base au préalable.

## 7. Jalons

- **J1** — `services/events.py` + outils événements + tests.
- **J2** — `get_saved_valuation`, `refresh_ticker` + tests + doc `aidd_docs/memory/api.md` §MCP.

## 8. Note de reprise

J1 et J2 implémentés sur `feat/mcp-annotations`.

- `services/events.py` porte `normalize_ref` (déplacé de `_event_ref`) et la
  validation date/libellé ; la route `/api/events` y délègue et garde ses 422.
- Outils ajoutés : `list_events`, `add_event`, `delete_event` (écriture, dans
  `WRITE_TOOLS`), `get_saved_valuation`, `refresh_ticker` (lecture ; le cache
  est une donnée dérivée, donc hors `WRITE_TOOLS`).
- Aucun outil n'écrit `valuation_settings` ni `ticker_refs` : vérifié par un
  test structurel qui balaie `mcp/`.
- Preuve réelle sur copie de base : événement stock `RI.PA` créé, listé puis
  supprimé ; `get_saved_valuation("RI.PA")` → `{"saved": null}` (aucun réglage
  enregistré) ; `cache.sqlite` du dépôt inchangé (empreinte vérifiée).
- Portes « Before commit » vertes. Reste : revue indépendante puis PR draft.
