# Codebase Map

```mermaid
flowchart TD
    Src["src/obole/"] --> Layers["api · services · engine · data · mcp · web"]
    Tests["tests/"] --> Py["pytest · hors réseau par défaut"]
    WebTests["web-tests/"] --> Front["Vitest + jsdom · Playwright e2e"]
    Chantiers["chantiers/"] --> Backlog["CHANTIERS.md · index + priorité"]
    Aidd["aidd_docs/"] --> Mem["mémoire projet + plans d'exécution"]
```

## Areas

- `src/obole/api/` : routes FastAPI (`app.py`), uploads bornés (`uploads.py`), service des
  assets avec hash de contenu (`static_files.py`).
- `src/obole/services/` : cas d'usage partagés API ↔ MCP (analyse, screener, indices,
  thèse, résultats d'entreprise, marques de versement de dividendes `dividend_marks.py`,
  portefeuille, watchlist, calendrier, changements, imports, sérialisation, comptes
  officiels ESEF `esef.py` + collecte `esef_sync.py`).
- `src/obole/engine/` : calcul pur (régression, labels, qualité, valorisation, dividende,
  portefeuille, screener, risque) — aucune I/O.
- `src/obole/data/` : I/O uniquement (`yahoo.py`, `cache.py`, `backup.py`, `health.py`,
  `ixbrl.py` analyseur iXBRL en flux, `esef_mapping.py` correspondance
  concepts → métriques (normalisation pure), `esef.py` API info-financière + lectures des comptes
  officiels, tables utilisateur : indices, thèses, portefeuille, points de contrôle,
  imports, watchlist, références de fenêtre, sources de société, fiches de résultats et
  marques de versement de dividendes ;
  données dérivées : journal `indicator_snapshots` et tables `esef_filings`/`esef_facts`).
  `services/esef_sync.py` orchestre la collecte ESEF (`obole esef-sync --ticker …` /
  `--universe` / `--all-known`).
- `src/obole/mcp/` : surface IA — un module par famille d'outils dans `tools/`.
- `src/obole/web/` : front sans build (voir §Front).
- `src/obole/config.py` : constantes et seuils (source unique).
- `src/obole/models.py` : contrats typés échangés entre couches.
- `src/obole/observability.py` : journalisation, `safe_label`, compteurs de santé.
- `tests/` : pytest ; le marqueur `network` isole les appels yfinance.
- `web-tests/` : Vitest + jsdom (parité et unitaires) et `e2e/` Playwright.
- `chantiers/` : une fiche spec par chantier ; `CHANTIERS.md` porte l'index et les priorités.
- `aidd_docs/` : mémoire projet (`memory/`) et plans d'exécution (`tasks/`).
- `scripts/esef-launchd.sh` : agent launchd utilisateur de mise à jour ESEF hebdomadaire
  (`install|uninstall|status`).
- `spikes/` : scripts de calibration jetables, exclus du lint et du format.

## Entry points

- `run.py` : lancement développement (uvicorn, sans reload).
- `src/obole/__main__.py` : commande `obole` (`--port`, `--mcp`, `--read-only` ;
  sous-commande `esef-sync --ticker …` / `--universe` / `--all-known` ; un bind
  non-loopback est refusé sans `OBOLE_ALLOW_REMOTE=1`).
- `src/obole/api/app.py` : application FastAPI.
- `src/obole/mcp/server.py` : serveur MCP (transport stdio).

## Front

Modules ES natifs de `src/obole/web/` : `app.js` (composant Alpine qui assemble les
mixins), `nav.js` (coquille : registre des espaces, rail, entrée active, exclusivité des
vues d'espace, retour à l'accueil), `search.js`, `screener.js`, `indices.js`, `index-perf.js` (performance comparée
des indices : helpers purs + mixin par catégorie), `charts.js`,
`cursor.js`, `measure.js`, `exportcsv.js`,
`events.js`, `settings.js`, `sections.js` (registre des sections et onglets), `summary.js`,
`portfolio.js`, `portfolio-dividends.js`, `dividend.js`, `valorisation.js`,
`risk.js`,
`thesis.js`,
`suivi.js`, `earnings.js` (onglet « Résultats » : sources de société, consigne,
historique des fiches), `watchlist.js`, `watchlist-dials.js`, `calendar.js`,
`conviction.js`, `conviction-mixin.js`, `markdown.js`.
Utilitaires : `api.js` (centralise tous les `fetch`), `thresholds.js`
(maths et seuils reçus de `/api/meta`), `theme.js` (charte couleur), `hero-zones.js`
(zones σ du graphe héro, présentation pure), `util.js` (slug,
parsing CSV et nombres).
