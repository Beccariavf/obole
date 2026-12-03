# #38 — Prompts MCP : les routines d'Obole en un clic

> **Statut :** en cours · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/prompts-mcp` · **Taille :** < 1 session

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Le serveur MCP (`mcp/server.py`, `mcp/tools/`) expose une cinquantaine d'**outils** mais aucun
**prompt** MCP : `src/obole/mcp` ne contient aucun `mcp.prompt()`. Chaque routine (revue de la
watchlist, analyse d'un nouveau titre, arbitrage entre deux titres) doit donc être redemandée à
la main à l'IA cliente, et la qualité de la méthode dépend de la formulation du jour. Le SDK
installé (`MCPServer`, v2) sait déclarer des prompts (`MCPServer.prompt`).

## 2. Objectif

Exposer trois prompts versionnés dans le dépôt, que l'IA cliente propose comme commandes, pour
que la méthode « droite d'Obole » soit appliquée de façon **reproductible**.

## 3. Non-objectifs

- Aucun appel LLM côté serveur (`PRD.md` §12.4) : un prompt est du texte.
- Aucun nouvel outil, aucun schéma, aucune UI.
- `revue_hebdo` ne cite pas encore `get_changes_since` ni `review_thesis` : #37 l'enrichira
  une fois #36 fusionné.

## 4. Exigences

- 4.1 Module `mcp/prompts.py` avec `register(server)`, appelé depuis `mcp/server.py` après les
  outils. Textes en français.
- 4.2 `revue_hebdo()` : classement de la watchlist par marge de sécurité, marges faibles ou
  négatives **et**, séparément, cours proches de la droite (la marge ne coïncide pas avec
  l'écart à la droite), thèses existantes à relire, points de contrôle ouverts, puis une
  synthèse courte en actions possibles. Aucune décision prise à la place de l'utilisateur.
- 4.3 `nouveau_titre(ticker)` : analyse (`get_stock_analysis`), lecture méthode (z, σ,
  potentiels, tendance, qualité, type d'entreprise), puis `write_thesis`, puis une **proposition**
  de tier argumentée. L'ajout à la watchlist reste un geste que l'IA propose, pas qu'elle impose.
- 4.4 `arbitrage(ticker_a, ticker_b)` : les deux analyses, le ratio (`get_ratio_analysis`), la
  comparaison marge (seulement si les titres sont suivis : `rank_watchlist` est le seul outil qui
  l'expose) / prix juste / potentiel 5 ans / qualité / tendance, et une conclusion qui expose
  l'arbitrage sans conseil personnalisé.
- 4.5 Chaque prompt rappelle les conventions (bleu = bien, rouge = mal ; z négatif = sous la
  droite) et précise qu'en mode lecture seule les outils d'écriture sont absents.
- 4.6 Les arguments sont validés (ticker non vide, normalisé comme
  `services.watchlist.normalize_ticker`).

## 5. Critères d'acceptation

- [x] Le serveur liste les 3 prompts (test dans `tests/test_mcp_prompts.py`).
- [x] **Test de cohérence** : tout nom d'outil cité entre backticks dans un prompt est un outil
      réellement enregistré (mode nominal). Ce test protège #37.
- [x] Un ticker vide ou invalide est refusé avec un message lisible.
- [x] Tests hors réseau, `ruff check .`, `ruff format --check .` et `mypy` verts.

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) n'est pas touchée.
- Le mode lecture seule masque toujours les outils d'écriture.
- stdout reste le canal du protocole : aucun `print()`.

## 7. Jalons

- **J1** — `mcp/prompts.py`, les trois prompts, les tests, les docs (`api.md` §MCP, `CHANTIERS.md`).

## 8. Note de reprise

**Fait (J1).** `mcp/prompts.py` déclare `revue_hebdo`, `nouveau_titre` et `arbitrage` via
`server.prompt(...)`, branchés depuis `mcp/server.py` après les outils. Les textes sont en
français, citent les outils entre backticks et rappellent les conventions (bleu = bien,
rouge = mal ; z négatif = cours sous la droite ; lecture seule ; aucun chiffre inventé).
`revue_hebdo` sépare la marge de sécurité de l'écart à la droite ; `arbitrage` ne compare la
marge que pour les titres suivis (`rank_watchlist`), faute d'outil qui l'expose ailleurs.
Validation des tickers par `normalize_ticker`, erreurs `MCPError(INVALID_PARAMS)` au message
lisible. Tests dans `tests/test_mcp_prompts.py` (dont la cohérence backticks ↔ outils
enregistrés, vérifiée sur un serveur nominal reconstruit). Docs : `aidd_docs/memory/api.md`
§MCP et `CHANTIERS.md`.

**Reste.** Revue indépendante intégrée (deux défauts de méthode corrigés) ; restent le merge
et le passage du statut à « fait ». #37 enrichira `revue_hebdo` avec `get_changes_since` et
`review_thesis` une fois #36 fusionné — le test de cohérence refusera ces noms tant que les
outils n'existent pas.
