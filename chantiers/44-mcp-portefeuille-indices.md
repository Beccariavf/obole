# #44 — MCP : performance du portefeuille et gestion fine des indices

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/mcp-portefeuille-indices` · **Taille :** ~1 session
> **Fiche parente :** série « MCP investisseur » (#39 → #45)

> **Convention de traçabilité.** Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Le MCP expose le résumé, les positions et le risque du portefeuille
(`mcp/tools/portfolio.py`), mais pas trois pages de l'application :

- **Performance** (#17.4) : `GET /api/portfolio/performance` → `portfolio_service.performance`
  (stats pondérées, mensuels, rétrospective, benchmark, période).
- **Dividendes** (#17.5) : `GET /api/portfolio/dividend-metrics` → `portfolio_service.dividend_page`
  (revenu par année, yield on cost, pilotage).
- **Détail d'un titre détenu** : `GET /api/portfolio/security` → `portfolio_service.security_detail`
  (perf cumulée vs benchmark) — série longue, à résumer.

Côté indices, « ajouter un titre à mon indice » impose aujourd'hui `update_index` avec la liste
**complète** des tickers (`mcp/tools/indices.py` l.140) : l'IA doit relire puis réécrire, avec un
risque d'effacement si elle oublie un membre.

## 2. Objectif

L'IA lit la performance et les dividendes du portefeuille comme la page, et ajoute/retire un
titre d'un indice sans réécrire sa composition.

## 3. Non-objectifs

- Pas de nouvelle métrique de portefeuille ; pas de modification de `services/portfolio.py` hors
  ce qui est strictement nécessaire.
- Pas de jalon 17.2 (positions consolidées) — chantier distinct.

## 4. Exigences

- 4.1 `get_portfolio_performance(account_id=None, benchmark=None, period=None, tag=None)` :
  sérialisé par `serialize.portfolio_performance_to_dict` ; erreurs `ValueError` → `ToolError`.
  Les séries longues éventuelles (courbes jour par jour) sont **omises** par défaut
  (`view="summary"`, réutiliser `_shared.validate_view`) et présentes en `view="full"`.
- 4.2 `get_portfolio_dividends(account_id=None, tag=None)` : `serialize.portfolio_dividend_page_to_dict`.
- 4.3 `get_holding_performance(ticker, benchmark=None)` : à partir de `security_detail`, renvoie
  un résumé — perf cumulée titre et benchmark, CAGR, dates — et la courbe seulement en `view="full"`.
- 4.4 `add_tickers_to_index(index_id, tickers)` et `remove_tickers_from_index(index_id, tickers)` :
  lisent la définition, appliquent l'ajout/retrait (dédoublonné, casse normalisée comme
  `update_index`), réécrivent via le cas d'usage existant. Retirer un ticker absent → `ToolError` ;
  vider complètement un indice → `ToolError` (utiliser `delete_index`). Ajoutés à `WRITE_TOOLS`.
- 4.5 Les docstrings citent les autres outils à enchaîner (`list_accounts`, `list_indices`).

## 5. Critères d'acceptation

- [x] Tests sur base jetable avec un compte et deux transactions (fixtures existantes de
  `tests/test_mcp_tools.py` ou équivalent) : performance et dividendes renvoient les mêmes clés que
  les routes ; `summary` ne contient aucune liste de plus de 400 éléments.
- [x] `add_tickers_to_index` conserve les membres existants ; `remove_tickers_from_index` refuse
  de vider l'indice.
- [x] `test_mcp_read_only.py` à jour (deux nouveaux outils d'écriture masqués).
- [x] Aucun appel réseau dans les tests (benchmark monkeypatché).
- [x] Portes « Before commit » vertes.

## 6. Invariants préservés

- Calibration Pernod verte.
- Snapshot de la base avant chaque écriture pilotée par l'IA.
- `WRITE_TOOLS` reste la seule liste qui sépare lecture et écriture.

## 7. Jalons

- **J1** — trois outils de lecture portefeuille + tests.
- **J2** — deux outils d'indice + tests + doc `aidd_docs/memory/api.md` §MCP.

## 8. Note de reprise

_Terminé — PR en brouillon ouverte._

- **Livré** : trois outils de lecture dans `mcp/tools/portfolio.py`
  (`get_portfolio_performance`, `get_portfolio_dividends`,
  `get_holding_performance`) et deux outils d'écriture dans `mcp/tools/indices.py`
  (`add_tickers_to_index`, `remove_tickers_from_index`, déclarés dans
  `WRITE_TOOLS`). Élagage récursif des listes de plus de
  `config.MCP_SUMMARY_MAX_LIST` (400) éléments en `view="summary"`
  (`_shared.compact_long_lists`) ; pour `get_holding_performance`, `chart` et
  `benchmark_curve` sont toujours remplacés en `summary`, même sous 400 points.
- **Tests** : `tests/test_mcp_portfolio_reads.py` (parité `full` avec les routes,
  résumé sans liste longue, ancrage commun titre/benchmark, CAGR, ticker
  vide/introuvable) et `tests/test_mcp_index_members.py` (membres conservés,
  casse normalisée, retrait absent refusé, indice non vidable).
  `tests/test_mcp_read_only.py` couvre les deux nouveaux outils d'écriture. Aucun
  réseau : prix/benchmark monkeypatchés, base temporaire.
- **Règle unique** : la normalisation des tickers vit dans
  `data/indices.normalize_tickers`, réexposée par `services/indices` et consommée
  par l'outil MCP (pas de copie locale).
- **Preuve réelle** : lecture sur la base réelle — `get_portfolio_performance`
  41 643 octets, `get_portfolio_dividends` 9 855 octets (aucun montant exposé).
  Sur une copie de base : indice 41 ajouté puis retiré `ZZ44.PA`, composition
  identique avant/après ; retrait absent et vidage refusés par `ToolError`.
- **Portes** : ruff check, ruff format --check, mypy et pytest `not network`
  vertes.
- **Suite** : rien en attente. Ne pas fusionner sans revue humaine ; mettre à
  jour `CHANTIERS.md` à la fusion (hors de cette fiche).
