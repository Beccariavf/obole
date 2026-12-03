# #36 — Journal des changements (snapshots + `get_changes_since`)

> **Statut :** en cours · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/journal-changements` · **Taille :** ~1 session

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Obole ne garde **aucun historique** de ses indicateurs : le cache (`data/cache.py`, table
`cache`) stocke des données brutes à TTL, et `services/watchlist.py::run` recalcule chaque ligne
(`WatchlistRow` dans `models.py` : `z`, `safety_margin_pct`, `pot_5y_pct`, `trend_gap_pct`,
`trend_bullish`, `tier`) sans rien persister. Une IA cliente branchée sur le MCP (#09) ne voit
donc que des **photos instantanées** : elle peut dire « Pernod est à z = −3,8 », jamais « Pernod
est passé sous −3 cette semaine » ni « trois titres sont entrés en marge de sécurité depuis
lundi ».

C'est le socle d'une démarche IA-first : #37 (revue de thèse) et la routine `revue-hebdo` de
#38 en dépendent.

## 2. Objectif

Persister une photo quotidienne des indicateurs de la watchlist et exposer à l'IA, via un outil
MCP en lecture, **les franchissements de seuils** survenus depuis une date.

## 3. Non-objectifs

- Aucune route REST ni aucune UI (une vue « journal » viendra plus tard si l'usage la justifie).
- Aucune photo hors watchlist (pas de screener, pas de portefeuille).
- Aucune purge ni rétention : une ligne par titre et par jour, le volume est négligeable (YAGNI).
- Aucun seuil nouveau : les franchissements réutilisent `engine/labels.py` et `config.py`.
- Aucun appel LLM côté serveur (`PRD.md` §12.4).

## 4. Exigences

- 4.1 Table `indicator_snapshots` (migration 8 → 9, `config.SCHEMA_VERSION = 9`) : `ticker`,
  `day` (ISO `AAAA-MM-JJ`), `tier`, `price`, `z`, `safety_margin_pct`, `pot_5y_pct`,
  `trend_gap_pct`, `trend_bullish` (0/1/NULL), `recorded_at` ; clé primaire `(ticker, day)`.
  Migration idempotente sur le modèle de `_migrate_7_to_8`.
- 4.2 `services/watchlist.py::run` enregistre une photo par ligne **sans erreur** (upsert : la
  dernière exécution du jour gagne). Un échec d'écriture est journalisé en `warning` et ne casse
  jamais le classement.
- 4.3 Helpers `data/cache.py` : `upsert_snapshots(rows)` et `list_snapshots(since: str | None)`.
- 4.4 Service `services/changes.py::changes_since(since)` : pour chaque titre, compare la photo la
  plus récente à la **photo de base** (la dernière au plus tard à `since` ; à défaut, la première
  après `since`, marquée `baseline="first_seen"`). Il renvoie les deltas numériques et des
  événements typés :
  - `z_label` : le libellé de `engine.labels.label_distance_sigma` a changé ;
  - `margin_sign` : la marge de sécurité a changé de signe (entrée ou sortie de marge) ;
  - `trend_flip` : `trend_bullish` a basculé ;
  - `tier_change` : le tier a changé.
  Titres triés : d'abord ceux qui ont des événements. `since` validé (date ISO, pas dans le
  futur), sinon `ValueError`.
- 4.5 Fonction `changes_for_ticker(ticker, since)` dans le même service, réutilisée par #37.
- 4.6 Outil MCP **en lecture** `get_changes_since(since: str)` (`mcp/tools/changes.py`), branché
  dans `mcp/tools/__init__.py`, **absent** de `WRITE_TOOLS`. Sa docstring explique à l'IA que
  l'historique ne commence qu'au premier classement de watchlist.

## 5. Critères d'acceptation

- [x] Une base v8 migre en v9 sans perte (`tests/test_schema_migration.py` étendu).
- [x] Deux `watchlist.run()` le même jour → une seule ligne par titre (upsert).
- [x] `changes_since` détecte chacun des 4 événements sur des photos synthétiques (tests purs,
      sans réseau).
- [x] `get_changes_since` est listé par le serveur MCP, y compris en lecture seule.
- [x] `ValueError` → `ToolError` lisible pour une date invalide ou future.
- [x] `pytest -m "not network" -p no:cov -p no:flask -p no:mock`, `ruff check .` et `mypy` (cible
      de `CLAUDE.md`) verts.

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) n'est pas touchée : on lit les résultats, on ne
  touche pas au calcul.
- `watchlist.run` garde son contrat (`WatchlistRun`) et son tri.
- Couches à sens unique : `mcp → services → data`, jamais l'inverse.

## 7. Jalons

- **J1** — Schéma v9 + helpers `cache` + tests de migration.
- **J2** — Enregistrement dans `watchlist.run` + service `changes` + tests.
- **J3** — Outil MCP + tests + docs (`api.md`/`data.md`, ce tableau, `CHANTIERS.md`).

## 8. Note de reprise

J1–J3 faits sur `feat/journal-changements` : schéma v9 (`indicator_snapshots`), helpers
`cache`, enregistrement en fin de `watchlist.run` (upsert, échec non bloquant), service
`changes` et outil MCP de lecture `get_changes_since`, avec leurs tests. Reste la revue
indépendante puis la PR en brouillon ; après fusion, #37 peut consommer
`changes_for_ticker`.
