# Data

Les sources, le pipeline et les règles de persistance.

## Sources

- **yfinance** : prix, comptes, identité, recherche. Limites assumées : ~20-30 ans de
  cours, ~4-5 ans de comptes, ~5 résultats de recherche maximum.
- **Comptes officiels ESEF** (#50) : rapports financiers annuels XHTML/iXBRL des valeurs
  françaises, collectés depuis l'API info-financière (DILA/AMF, jeu `flux-amf-new-prod`)
  par mnémonique Euronext. Le paquet `.zip`/`.xbri` est lu en flux (sans extraction) par
  `data/ixbrl.py`, qui ne garde que les faits numériques non dimensionnels `ifrs-full` et
  extensions. Seuls les faits extraits sont conservés ; les paquets restent sur la source
  officielle.
- **Saisie manuelle** : comptes importés ou corrigés par l'utilisateur (CSV Excel FR,
  export courtier, collage).
- **Données utilisateur** : portefeuille, thèses, points de contrôle, indices, événements,
  paramètres, brouillons d'import, sources de société et fiches de résultats.

## Pipeline

```mermaid
flowchart LR
    Yahoo["yfinance"] --> Cache["cache.sqlite · TTL"]
    Manual["saisie manuelle"] --> Cache
    Cache --> Analysis["services/analysis"]
    Analysis --> Engine["engine/ · calcul pur"]
    Engine --> Serialize["services/serialize"]
    Serialize --> Web["web/"]
    Serialize --> MCP["mcp/"]
```

## Models

- Pas de modèle entraîné : la « méthode » est une régression déterministe, pas un ML.
- Deux séries de prix, deux usages : `raw` (Close brut) pour la valorisation, `adjusted`
  (Adj Close, dividendes réinvestis) pour la performance passée. `analysis.py` fait donc
  deux régressions (`reg_raw`, `reg_adj`).
- La décimation des séries de graphe (`services/serialize._downsample`) conserve le premier
  **et le dernier** point : le dernier cours reste le point courant du graphe et des KPI
  live (sinon ils s'arrêtaient quelques séances avant l'en-tête).
- **Schéma financier (#49)** : `config.FINANCIAL_METRICS` est la source unique des
  postes (Revenus ← `Operating Revenue`/`Total Revenue`, Charges d'exploitation ←
  `Operating Expense`, Bénéfice net ← `Net Income Common Stockholders`/`Net Income`,
  BNPA dilué ← `Diluted EPS` sinon Bénéfice net ÷ actions, Actif net ←
  `Stockholders Equity`, Écarts ← `Goodwill And Other Intangible Assets`, actions ←
  `Ordinary Shares Number`). Coût du risque, encours de crédits, CSM, CET1 et
  Solvabilité II ne sont jamais déduits de yfinance : saisie/import (#50). ROTE utilise
  l'actif net tangible moyen (ouverture + clôture si les deux exercices existent, sinon
  clôture) ; ROE reste sur la clôture. Les colonnes d'exercice sont triées du plus
  récent au plus ancien pour tous les schémas.

## Reproducibility

- La calibration est figée par un test réseau (`RI.PA`, `z = −3.81`, tolérance 0.15).
- La fixture de parité Python ↔ JS est régénérée par
  `tests/fixtures/generate_regression_parity.py`.

## Cache

- Un seul fichier SQLite (`cache.sqlite`), pas d'ORM ; blobs picklés par `(ticker, kind)`
  avec un timestamp.
- TTL : prix 1 jour, comptes et identité 7 jours, absence de comptes 6 heures (cache
  négatif), recherche 1 jour.
- L'identité porte `dividend_date` (prochain **paiement** de dividende, lu de
  `t.calendar`), distinct de `ex_dividend` (détachement) ; la clé `Dividend Date`
  est souvent absente chez yfinance pour les valeurs européennes, d'où un champ
  `None` fréquent (jamais un substitut sémantiquement faux). Le champ est optionnel et
  ajouté sans incrément de `MODEL_VERSION` : une identité cachée avant #47 reste
  valide et vaut simplement « paiement inconnu » (`None`) — pas d'invalidation
  globale du cache.
- Écritures : retry borné sur `database is locked` (`config.SQLITE_WRITE_RETRIES`,
  back-off linéaire) — un verrou temporaire ne fait pas échouer une analyse ; un verrou
  permanent remonte après un nombre borné de tentatives.
- `OBOLE_CACHE_DB` redirige la base (tests, e2e) ; `OBOLE_DATA_DIR` déplace les données
  utilisateur hors du paquet installé.
- Le schéma est versionné par `config.SCHEMA_VERSION` (v11) et des migrations dans
  `data/cache.MIGRATIONS` ; une base ancienne est mise à niveau à l'ouverture.
- Watchlist (#25) : `watchlist_items` (ticker PK, tier 1..3, `added_at` préservé au
  changement de tier) et `ticker_refs` (date ISO de début de la fenêtre de confiance,
  indépendante de l'appartenance). Le prix juste n'est pas dupliqué : il reste dans
  `valuation_settings`.
- Résultats d'entreprise (#46) : `company_sources` (PK `ticker`) garde le site
  relations investisseurs, l'ISIN et le LEI — saisis dans le front, lus par l'IA,
  jamais écrits par le MCP. `earnings_reports` (UNIQUE `ticker, period`) garde une
  fiche par publication : date, markdown et sources citées en JSON ; réenregistrer
  une période **remplace** la fiche (upsert, `created_at` préservé), les autres
  périodes coexistent. Ces deux tables sont des données utilisateur, donc
  sauvegardées ; une archive d'avant #46 reste restaurable (tables traitées comme
  vides).
- Journal des changements (#36) : `indicator_snapshots` (PK `ticker, day`) garde une
  photo quotidienne des indicateurs de watchlist — tier, cours, z, marge, Pot. 5A,
  écart à la droite, tendance. Chaque `watchlist.run` l'alimente (upsert : la dernière
  exécution du jour gagne) ; c'est une donnée **dérivée**, hors sauvegarde utilisateur,
  et son échec d'écriture ne casse jamais le classement.
- Comptes officiels ESEF (#50) : `esef_filings` (PK `file_id` = nom de fichier DILA,
  identité société, date, titre, URL, `period_end`, `status` ∈ `ok`/`not_esef`/`not_annual`/
  `error`, erreur, `fact_count`, `processed_at`) et `esef_facts` (PK `file_id`, `concept`
  normalisé `prefixe:Nom`, période début/fin — début NULL pour un instant —, valeur,
  unité, `decimals`), index sur `esef_filings(ticker)`. Ce sont des tables **dérivées**
  (retéléchargeables depuis la source officielle) : exclues de la sauvegarde/restauration
  utilisateur et des copies de sécurité. Deux lectures dans `data/esef.py` :
  `facts_latest(ticker)` (dépôt `ok` publié le plus récemment pour chaque concept ×
  période × unité) et `facts_as_reported(ticker)` (dépôt `ok` dont l'exercice
  `period_end` est celui du fait), toutes deux en
  `{(concept, period_start, period_end, unit): value}` avec `unit` en QName XBRL brut
  (`iso4217:EUR`, `xbrli:shares`, ratio `iso4217:EUR/xbrli:shares`). Un dépôt `error`
  est retenté à la collecte suivante ; `not_esef`/`not_annual` sont ignorés.

## Dégradation

- Un bloc yfinance qui échoue renvoie `None` : jamais de crash sur un champ vide.
- Un ticker sans données lève `TickerNotFound` pour l'API.
- Les manques de comptes sont signalés par des `warnings` (badges de fiabilité), pas par
  une erreur.
- Chaque écriture **de données utilisateur** pilotée par l'IA copie la base au préalable
  (`cache.sqlite.bak`) ; les données dérivées (cache, journal `indicator_snapshots`,
  tables ESEF) en sont exclues.
- **Rendement TTM d'ACA.PA (11,2 %) — limite de yfinance, non maquillée (#49 4.8).**
  `yf.Ticker("ACA.PA").dividends` et `info` portent deux versements en 2026 : 1,13 € le
  26/05/2026 et 0,57 € le 13/10/2026. yfinance en déduit `dividendYield = 11,22 %` et
  `dividendRate = 1,70` sur douze mois glissants, alors que le dividende annuel de
  référence est 1,13 €. Obole lit ces instantanés tels quels (`info` -> `Identity`) et
  agrège les événements par année civile pour `per_share` (2026 = 1,70 €) sans corriger
  la source : le rendement affiché reste celui de yfinance.

## Sauvegarde

- `data/backup.py` exporte et restaure les données utilisateur en JSON (hors cache),
  y compris `watchlist_items`, `ticker_refs`, `company_sources` et `earnings_reports`.
  Les tables dérivées (`cache`, `indicator_snapshots`, `esef_filings`, `esef_facts`) ne
  sont ni exportées ni restaurées, et la copie de sécurité `cache.sqlite.bak` les vide.
  Une archive v7 reste restaurable (tables absentes traitées comme vides).
  `valuation_settings` reste **hors** du registre de
  sauvegarde : l'y ajouter exigerait de préserver la table lors d'une restauration
  d'archive ancienne (sinon les prix justes enregistrés seraient effacés) — gap connu,
  hors #25.
- `cache.sqlite*`, `logs/`, `thesis_assets/` et `exemple/` sont hors dépôt (`.gitignore`).
