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
  paramètres, brouillons d'import, sources de société, fiches de résultats et marques de
  versement de dividendes.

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

## Comptes officiels ESEF (#50)

- **Correspondance** : `config.ESEF_METRIC_MAP` est la source unique des expressions
  ordonnées (`ifrs-full:Nom` exact ou `*:Nom` local quel que soit le préfixe d'extension),
  avec restrictions éventuelles par schéma (`industrial`/`financial`) ou profil
  (`bank`/`insurer`). `data/esef_mapping.py::map_facts` est pur : flux = faits de durée
  ~12 mois finissant à la clôture, stocks = faits instantanés à la clôture, année = année
  de la date de clôture (un exercice clos fin juin 2025 vaut 2025), première expression
  dont tous les termes existent. Les unités sont contrôlées : monétaire = une seule devise
  `iso4217:*` retenue (la devise attendue si elle figure dans les faits, sinon la devise
  majoritaire déterministe), BPA = devise/actions (`xbrli:shares`), actions =
  `xbrli:shares`. Si la devise des comptes yfinance (`Identity.financial_currency`, à
  défaut `currency`, pour les sociétés qui cotent dans une devise et publient dans une
  autre) est absente des faits alors que ceux-ci portent une autre devise, aucune valeur
  ESEF n'est utilisée et un avertissement est journalisé.
- **Conventions de signe et de périmètre** : CAPEX = acquisitions corporelles +
  incorporelles en valeur absolue, stocké positif comme dans le tableau yfinance, et
  `Free Cash Flow = Cash-flow d'exploitation − |CAPEX|` ; Dette brute = emprunts courants et
  non courants **hors dettes locatives** (IFRS 16), `Dette nette = Dette brute −
  Trésorerie` ; Coût du risque en valeur absolue ; CSM = CSM des passifs + CSM des actifs
  (la CSM en position d'actif reste une marge positive, on additionne) ; EBITDA, Ratio
  CET1, Ratio Solvabilité II et Ratio combiné ne sont jamais mappés (absents des états
  IFRS/ESEF ou chiffres publiés hors états).
- **Fusion** : `data/yahoo.py::fetch_fundamentals` applique **yfinance → manuel → ESEF**
  via `data/fundamentals.py::merge_sources` (couches ordonnées, dérivés recalculés une
  seule fois par `_derive`) : **les comptes officiels ESEF gagnent toujours**, la saisie
  manuelle prime sur yfinance et comble ce que l'ESEF ne porte pas (CET1, Solvabilité II,
  exercices antérieurs à l'ESEF, métriques introuvables). L'ESEF ajoute aussi ses
  exercices (`esef_years` trié dans `Fundamentals`, `MODEL_VERSION` v11). Décision de
  l'utilisateur après la première collecte : le chiffre officiel fait foi, même face à
  une saisie.
- **Purge du cache** : `services/esef_sync.py::run_sync` purge le cache `fundamentals` du
  ticker dès qu'une exécution écrit de nouveaux faits ; la fiche relit et fusionne. Un
  ticker sans dépôt (ex. Euronext Growth) est simplement « aucun dépôt », pas une erreur.
- **Recherche des dépôts** : par mnémonique Euronext (ticker Yahoo sans suffixe), puis,
  si elle ne renvoie rien, par **ISIN** — celui saisi dans « Sources de la société », à
  défaut `config.ESEF_ISIN_OVERRIDES`. La base DILA porte des mnémoniques erronés ou
  périmés (Amundi « ALUN », Coface sous un code factice (huit 9), Ayvens « ALD », Robertet « RBT ») et
  yfinance ne donne pas l'ISIN des valeurs françaises. Les émetteurs étrangers (Airbus,
  Stellantis, STMicroelectronics, Euronext, Eurofins) ne déposent pas à l'AMF : ils
  restent sur yfinance.
- **Univers et mise à jour** : `obole esef-sync --universe` collecte l'univers du screener
  français à capitalisation ≥ `config.ESEF_UNIVERSE_MIN_CAP` ∪ watchlist ∪ positions
  détenues du portefeuille (dédoublonné, ordre stable). Si l'univers Yahoo est indisponible,
  repli journalisé sur watchlist ∪ portefeuille ∪ `config.UNIVERSE_FR`. L'agent launchd
  utilisateur s'installe avec `scripts/esef-launchd.sh install` (plist
  `~/Library/LaunchAgents/fr.obole.esef-sync.plist`, lundi 07:30, `RunAtLoad` faux,
  commande `<racine>/.venv/bin/python -m obole esef-sync --universe`, sortie
  `<racine>/logs/esef-sync.log` ; `ESEF_LAUNCHD_DIR` surcharge le dossier cible pour les
  tests). Le résumé de dernière exécution est conservé dans le cache (donnée dérivée).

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
  `Ordinary Shares Number`). Coût du risque, encours de crédits et CSM ne sont jamais
  déduits de yfinance : ils viennent des comptes officiels ESEF (#50) ou de la
  saisie/import ; Ratio CET1, Ratio Solvabilité II et Ratio combiné restent
  saisis/importés (chiffres publiés, jamais estimés ni déduits de l'ESEF ; « Ratio
  combiné » est un poste source accepté par l'import CSV et `propose_import`). ROTE
  utilise l'actif net tangible moyen (ouverture + clôture si les deux exercices
  existent, sinon clôture) ; ROE reste sur la clôture. Pour un assureur (#51), les
  dérivés « Capitaux propres + CSM nette » = Actif net + CSM × (1 −
  `INSURER_CSM_TAX_RATE` / 100) avec un taux normatif de 25 % (la convention varie selon
  l'assureur), et sa version par action (÷ Actions en circulation) ; `None` si Actif net
  ou CSM manque. Les colonnes d'exercice sont triées du plus récent au plus ancien pour
  tous les schémas.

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
- Le schéma est versionné par `config.SCHEMA_VERSION` (v12) et des migrations dans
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
- Marques de versement (#52) : `dividend_marks` (PK `ticker, pay_date`, `kind`
  ∈ `config.DIVIDEND_MARK_KINDS` : `acompte` / `exceptionnel`, `created_at` ISO)
  porte le jugement humain sur un versement précis. Donnée utilisateur, sauvegardée
  et restaurée (une archive d'avant v12 reste restaurable, table absente = vide) ;
  jamais écrite par le MCP. Les marques sont lues **à la requête** par
  `services/analysis` (pas figées dans le cache des comptes) : modifier une marque
  est visible au rechargement de la fiche sans attendre un TTL.
- Rendement du dividende « en vigueur » (#52) : `engine/dividends.py` remplace la
  fenêtre glissante de 365 jours par la somme des `k` derniers versements, `k`
  étant la cadence déduite des années civiles passées (mode sur 3 années parmi les
  4 dernières, borné à [1, 4], 1 sans historique). Un versement marqué
  `exceptionnel` est exclu ; un acompte marqué conserve le rendement d'avant
  l'acompte jusqu'au solde ; une suspension au-delà de 1,5 cycle (cadence 1) ou
  1,5 cycle + 60 jours (cadence > 1) met le rendement à 0 (le trou BCE 2020-2021
  d'ACA reste visible) ; `rhythm_alerts` signale un versement non marqué des 365
  derniers jours à moins de 0,6 cycle du précédent. Constantes dans `config.py`
  (`DIVIDEND_CADENCE_*`, `DIVIDEND_SUSPENSION_*`, `DIVIDEND_RHYTHM_ALERT_CYCLE`,
  `DIVIDEND_MARK_KINDS`).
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
- **Rendement d'ACA.PA (#52) — limite de yfinance traitée par la règle et les marques.**
  `yf.Ticker("ACA.PA").dividends` et `info` portent deux versements en 2026 : 1,13 € le
  26/05/2026 et 0,57 € le 13/10/2026. yfinance en déduit encore `dividendYield = 11,22 %`
  et `dividendRate = 1,70` sur douze mois glissants, alors que le dividende annuel de
  référence est 1,13 €. Obole n'utilise plus `identity.dividend_yield` pour `yield_pct` :
  il applique la règle « dividende en vigueur » (cadence annuelle déduite des années
  passées → dernier versement 0,57 €, soit ≈ 3,8 % au cours de décembre 2026) et signale
  le versement du 13/10/2026 par `rhythm_alerts`. L'utilisateur peut le marquer comme
  `acompte` dans la section Dividende : le rendement revient alors à 1,13 € (~7,6 %) et
  l'alerte disparaît. La limite de source n'est pas maquillée : elle est rendue visible
  et corrigible par un geste explicite, persisté dans `dividend_marks`.

## Sauvegarde

- `data/backup.py` exporte et restaure les données utilisateur en JSON (hors cache),
  y compris `watchlist_items`, `ticker_refs`, `company_sources`, `earnings_reports` et
  `dividend_marks`. Les tables dérivées (`cache`, `indicator_snapshots`, `esef_filings`,
  `esef_facts`) ne sont ni exportées ni restaurées, et la copie de sécurité
  `cache.sqlite.bak` les vide. Une archive v7 (ou v11, sans `dividend_marks`) reste
  restaurable (tables absentes traitées comme vides).
  `valuation_settings` reste **hors** du registre de
  sauvegarde : l'y ajouter exigerait de préserver la table lors d'une restauration
  d'archive ancienne (sinon les prix justes enregistrés seraient effacés) — gap connu,
  hors #25.
- `cache.sqlite*`, `logs/`, `thesis_assets/` et `exemple/` sont hors dépôt (`.gitignore`).
