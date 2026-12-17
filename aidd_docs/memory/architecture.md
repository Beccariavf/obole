# Architecture

Le « pourquoi » des couches et des choix. La liste canonique des invariants à ne pas
casser vit dans `CLAUDE.md` §Invariants : ce fichier ne la duplique pas.

## Stack

- Python 3.11+ / FastAPI (uvicorn) pour l'API et le service des assets.
- Front **sans build** : HTML + modules ES natifs + Alpine.js ; Plotly, Alpine et Inter
  sont vendorisés dans `src/obole/web/vendor/` — aucune dépendance CDN.
- SQLite (stdlib `sqlite3`, pas d'ORM) pour le cache et toutes les données utilisateur.
- `yfinance` épinglé pour les prix et les comptes ; numpy/pandas pour le calcul ; SDK MCP
  v2 pour la surface IA.

## How it fits together

```mermaid
flowchart LR
    Web["web/ · modules ES"] --> API["api/ · FastAPI"]
    API --> Services["services/ · cas d'usage"]
    MCP["mcp/ · stdio"] --> Services
    Services --> Engine["engine/ · calcul pur"]
    Services --> Data["data/ · I/O"]
    Data --> Yahoo["yfinance"]
    Data --> DB["cache.sqlite"]
```

Les dépendances vont dans **un seul sens** : `web → api → services → engine → data`.
`mcp/` est une seconde surface d'entrée vers `services/`. `engine/` n'importe jamais
`data/` ni `services/` ; `data/` est la seule couche qui touche le réseau et le disque.

## Key decisions

- **`engine/` pur** (zéro I/O, numpy/pandas only) : la méthode est testable sans réseau et
  sans base.
- **Tout passe par le cache** : aucun module hors `data/` n'appelle yfinance ; le cache
  absorbe la fragilité de la source.
- **`config.py` source unique** des constantes et seuils ; aucun nombre magique ailleurs.
- **`observability.py` module feuille** : toutes les couches peuvent l'importer, il
  n'importe rien de l'application.
- **`models.py` contrats typés** : tout champ potentiellement absent de yfinance est
  `Optional` explicite ; l'absence se gère, elle ne crashe pas.
- **Sobriété assumée** : pas d'ORM, pas de build front, dépendances minimales. Une
  fonction pure plutôt qu'une abstraction.
- **Localhost seulement** : un bind non-loopback est refusé sans `OBOLE_ALLOW_REMOTE=1`.
  L'outil n'a pas d'auth, l'exposer serait une faille.
- **MCP : stdout est le canal du protocole** ; la journalisation passe par `observability`
  (stderr). Jamais de `print()` dans cette couche.

## Gotchas

- yfinance est limité : ~20-30 ans de cours mais ~4-5 ans de comptes ; `yf.Search`
  plafonne à ~5 résultats. On gère ces manques par des `warnings`, jamais par un crash.
- Deux séries de prix, deux usages : `raw` pour la valorisation, `adjusted` pour la
  performance. Les confondre fausse toute la fiche.
- La régression est recalculée à trois endroits (serveur + deux calculs client) : toute
  modification de formule doit toucher les trois (détail dans `CLAUDE.md` §Invariants).
- Les moyennes mobiles sont précalculées serveur sur la série pleine, puis décimées.
- Les **séries de risque** (#33 : chute, volatilité) suivent le même patron :
  calculées par `engine/risk.py` sur la **pleine résolution ajustée**, puis
  réindexées sur la grille décimée du cours. Le 12-1 se mesure sur les cours
  **bruts** des deux côtés (titre et CAC 40) ; un panier porte donc une seconde
  série chaînée sur les cours bruts de ses membres. Le benchmark `^FCHI` est lu
  une fois par requête via `data/` (cache TTL) ; indisponible, ses champs valent
  `None` et la fiche reste servie.
- La table **« monde de Markovitz »** est recalculée CÔTÉ CLIENT dans la section
  **Valorisation** (#33) : σ de bande, z, pente, MM court/long et confiance `1 − R²`
  sur la fenêtre choisie. Seules les fenêtres du sélecteur viennent du serveur
  (`config.MARKOWITZ_TABLE_WINDOWS`, exposé sous `markowitz` dans `/api/meta`).
  Depuis #40, un **miroir serveur** (`services/regression_windows.py`, outil MCP
  `get_regression_windows`) rejoue la même table sur la **pleine résolution** ;
  le front, lui, reste sur la série décimée — écart assumé et documenté.
- Le screener écrit en base depuis plusieurs threads : SQLite en WAL avec `busy_timeout`.
- `spikes/` contient des scripts de calibration jetables, exclus du lint et du format.
- **Correspondance ESEF (#50)** : `data/esef_mapping.py` traduit les faits officiels en
  métriques canoniques. C'est une **normalisation pure** (aucune I/O), au même titre que
  `data/fundamentals.build_table` pour yfinance : elle vit donc dans `data/`, pas dans
  `engine/`, sinon `data/yahoo.py::fetch_fundamentals` (qui fusionne yfinance → manuel →
  ESEF via `data/fundamentals.merge_sources`, puis cache le résultat) importerait
  `engine/` à contre-sens. Pour la même raison, `financial_profile` (banque/assureur,
  classement d'une étiquette d'industrie comme `CompanyKind`) vit dans `models.py`.
- **Analyseur iXBRL ciblé (#50)** : `data/ixbrl.py` lit en flux (stdlib `iterparse` +
  nettoyage des éléments, `zipfile` sur le membre `*/reports/*.xhtml|*.html`, à défaut un
  paquet imbriqué puis tout `.xhtml`/`.html` hors `META-INF/` — dépôts 2020 non normalisés)
  et ne garde
  que les `ix:nonFraction` non dimensionnels (un contexte avec `xbrldi:*` dans
  `segment`/`scenario` est exclu). Le XHTML doit être **bien formé** : un `.html` mal
  formé finit en statut `error`, pas de parseur tolérant (seules les entités HTML nommées
  sont traduites). L'exercice est la date de fin **la plus récente** des durées ~12 mois. Pièges couverts : guillemets
  simples, espaces insécables dans les nombres, balises imbriquées, `scale`/`sign`,
  formats ixt v4/v5 (`num-dot-decimal`, `num-comma-decimal`, `numdotdecimal`,
  `numcommadecimal`, `zerodash`/`fixed-zero`), unités ratios, doublons contradictoires
  (garde la plus grande précision `decimals` et journalise un WARNING). Un dépôt sans
  fait `ifrs-full` est `not_esef` ; sans durée dominante ~12 mois (355-375 j) il est
  `not_annual`. Le parseur ne fait ni réseau ni base : `data/esef.py` porte l'API
  info-financière (client HTTP injectable pour les tests) et `services/esef_sync.py`
  l'orchestration séquentielle.
- Les assets statiques sont servis avec un hash de contenu (`/static/x.js?v=<hash>`),
  donc un simple rechargement de page suffit côté front.
