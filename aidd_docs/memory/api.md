# API

La surface HTTP : son style, ses ressources et ses contrats.

## Style

- REST JSON, FastAPI ; `api/app.py` **expose ~95 routes** et sert aussi le front.
- Base `/api` ; routes **fines** : elles valident et délèguent à `services/`, jamais à
  `engine/` directement.
- Assets statiques servis par `api/static_files.py` avec un hash de contenu
  (`/static/x.js?v=<hash>`) : cache immuable pour une URL versionnée, `no-cache` sinon.

## Resources

- Analyse : stock, ratio, recherche, refresh.
- Indices personnalisés (catégories + compositions), événements, saisie manuelle.
- Performance comparée d'une catégorie d'indices (#53) :
  `GET /api/indices/categories/<id>/performance` (404 si catégorie inconnue) —
  séries de panier et CAC 40 (`CACC.PA`) en base 100 au début commun, grille
  alignée décimée, CAGR 1A/3A/5A sur pleine résolution, médiane/écart/intensité
  par horizon, erreurs isolées par indice et benchmark indisponible signalé.
- Imports pilotés : `GET/POST/DELETE /api/imports` — l'IA ne crée qu'un brouillon, seule
  une route REST applique (jamais un outil MCP).
- Screener de l'univers français.
- Watchlist (#25) : `GET /api/watchlist`, `PUT`/`DELETE` sur `api/watchlist/items/<ticker>`,
  `PUT`/`DELETE` sur `api/watchlist/ref/<ticker>`, `POST /api/watchlist/run`. `GET /api/stock`
  porte un bloc `watch` (tier, référence, stats) ajouté par la route, et `/api/meta`
  expose `watch` (tiers, points minimum d'une référence, plafond).
- Résultats d'entreprise (#46) : sources de la société (`GET/PUT
  /api/earnings/<ticker>/sources`), fiches (`GET /api/earnings/<ticker>`,
  `PUT`/`DELETE /api/earnings/<ticker>/<period>`) et consigne
  (`GET /api/earnings/<ticker>/prompt`). Le `PUT` de fiche est la route de
  **semis de test et de secours** : l'écriture nominale passe par le MCP.
- Marques de versement de dividendes (#52) : `GET /api/dividends/<ticker>/marks`
  (dictionnaire date ISO → type de marque), `PUT /api/dividends/<ticker>/marks/<pay_date>`
  (corps avec `kind` valant `acompte` ou `exceptionnel`, 422 sinon ou si la date n'est
  pas ISO stricte) et `DELETE /api/dividends/<ticker>/marks/<pay_date>` (retire la
  marque).
  Donnée utilisateur (`dividend_marks`), lue à la requête par `/api/stock/<t>`,
  jamais écrite par le MCP (aucun outil d'écriture).
- Calendrier (#47) : `GET /api/calendar?indices=0|1`. Résultats (seulement une
  date **non estimée**), détachements et paiements de dividendes du portefeuille
  détenu ∪ watchlist (∪ membres des indices personnalisés en option), dans la
  fenêtre `[J − CALENDAR_PAST_DAYS, J + CALENDAR_FUTURE_DAYS]` (28 / 180). Chaque
  événement porte `date`, `ticker`, `name`, `kind`, `past`, `amount_per_share`,
  `amount_note`, `held_qty`, `expected_total`, `currency` et `in_lists` ;
  `in_lists` dit
  d'où vient le ticker (portefeuille, watchlist, indice). Le montant est le
  **dernier dividende versé** (lu du cache, marqué « dernier versé ») ; une ligne
  détenue porte `expected_total = quantité × montant`. Un ticker en erreur est
  ignoré et signalé dans `warnings` (pas de 500 global) : une panne réseau rend
  une identité squelettique que le service traduit en warning, sans la cacher.
  **Limite de source** : le paiement n'est émis que si yfinance expose
  `Dividend Date` (souvent absent des valeurs européennes) ; le détachement
  (`ex_dividend`) reste servi pour toutes.
- Comptes officiels ESEF (#50) : `GET /api/esef/status` (valeurs couvertes, dépôts par
  statut, dernière exécution, 20 dernières erreurs avec ticker et message) et
  `GET /api/esef/<ticker>?version=latest|reported` (métriques officielles par exercice après
  correspondance + liste des dépôts). Logique dans `services/esef.py`.
- Paramètres, sauvegarde/restauration, santé.

## Contracts

- `/api/meta` sérialise les seuils de `config.py` : **source unique** consommée par le
  front au démarrage. Aucun seuil littéral côté JS. La table Markovitz y lit ses
  fenêtres (`markowitz.table_windows`) ; le calendrier y lit la sienne
  (`calendar.past_days` / `calendar.future_days`). Le graphe « Prix et valorisation » (#34) y lit
  `valuation_chart` (`years`, `fan_growth_span`, `fan_multiple_span`, `y_cap`,
  `gap_ratio_limit`). Le Quantitatif y lit `quant_groups` (industrielles) et
  `financial_quant_groups` (#51 : taxonomie par profil `bank` / `insurer` / `other`).
  Le bloc `dividend` expose `mark_kinds` (#52 : `config.DIVIDEND_MARK_KINDS`) pour le
  sélecteur de marque du front. Le bloc `index_perf` (#53) expose `presets`,
  `default_period`, `horizons`, `levels_pts`, `max_points` et `benchmark`
  (`ticker`, `label`) pour le graphe de performance comparée des indices.
- **Résumé financier (#49)** : pour une valeur `kind="financial"`, `summary` omet
  les cartes/lignes sans objet (Marges, ROCE/ROIC, Dette nette/EBITDA, couverture des
  intérêts, P/FCF, P/OCF, P/S, croissance du CA). La carte Valorisation porte P/E, P/B,
  P/TBV (cours ÷ actif net tangible par action), forward P/E ; Rentabilité ROE/ROTE
  1A/5A ; la carte **Métier** porte, selon `identity.financial_profile` (`bank`,
  `insurer`, `other`), le coefficient d'exploitation et le coût du risque (pb) ou la
  croissance de la CSM 1A ; Santé porte Ratio CET1 (banque) ou Ratio Solvabilité II
  (assureur), Goodwill/Assets, Actions 3A (Altman/Piotroski restent à `null` avec la
  note « Non applicable aux financières ») ; Croissance porte Revenus et BPA. Le schéma
  `fundamental_metrics` accepte à l'import/export CSV les postes financiers
  (`Revenus`, `Charges d'exploitation`, `BNPA dilué`, `Écarts d'acquisition et
  incorporels`, `Actions en circulation`, `Coût du risque`, `Encours de crédits
  clients`, `CSM`, `Ratio combiné`, `Ratio CET1`, `Ratio Solvabilité II` et leurs
  dérivés, dont `Capitaux propres + CSM nette` et sa version par action) ; les postes
  métier absents de yfinance ne sont jamais inventés. Les colonnes du tableau des
  comptes sont toujours triées du plus récent au plus ancien.
- **Calculatrice financière et réglages (#49/#51)** : `fundamentals.valuation_calc` d'une
  financière propose `eps` (PER) et `tbv` (Actif net tangible par action, P/TBV) pour une
  banque ou un profil `other`, et pour un **assureur** `eps`, puis `csm_book` (« Capitaux
  propres + CSM nette/Action », multiple `P/(CP+CSM)`), puis `tbv` ; le payload porte
  `default_metric` (`csm_book` pour un assureur, `eps` sinon) pour la sélection par défaut
  du front. La médiane de `csm_book` reste vide (`{}`) sans historique
  `P/(CP+CSM)` dans `fundamentals.valuation`. Plus `justified_ptbv` = (ROTE moyen 5A − g)
  / (Ke − g), `null` si Ke ≤ g ou ROTE absent. Les réglages `financial_cost_of_equity`
  (défaut 10 %) et `financial_growth` (défaut 2 %) vivent dans `SETTING_DEFS`, groupe
  `financieres`, et `/api/settings` ; `/api/meta` expose aussi `summary_colors` (seuils du
  Résumé, dont `cet1`, `solvency2`, `coefficient_operationnel`, `cost_of_risk_bp`,
  `rote_1y/5y`, `csm_growth_1y`).
- `/api/health` renvoie 503 si SQLite ou le cache est hors service.
- Les erreurs remontent en `HTTPException` avec un message lisible ; les erreurs métier
  typées (`IndexNotFound`, `ThesisNotFound`) sont traduites en 404.
- Les uploads sont plafonnés avant lecture (CSV, archive de sauvegarde, image de thèse).
- La sérialisation vit dans `services/serialize.py`, partagée API ↔ MCP : `api/` ne
  contient pas de logique de présentation.
- Watchlist (#25/#25.2) : la ligne est en **total-return** (dividendes réinvestis,
  `regression_adj`) ; le prix juste enregistré est **lu** de `valuation_settings` et prime ;
  à défaut, le prix juste est le prix d'entrée à **12 %/an** jusqu'à la droite à 5 ans
  (`fair_price_source="regression"`, `target_yield=12`), converti en unités du cours brut.
  La marge est `engine.valuation_calc.safety_margin` et la fenêtre de confiance
  `services.analysis.reference_window` (référence persistée sinon 20 ans). La marge de
  repli ne coïncide donc plus avec `trend_gap_pct`. La fiche (`/api/stock`) garde la
  droite **brute** de valorisation. Les routes de référence ne sont pas exposées en
  écriture MCP (jugement humain).
- `/api/watchlist/run` : chaque ligne porte `pot_5y_pct` et `pot_5y_source`
  (`valuation` si un prix juste enregistré existe, `regression` sinon) ; le summary MCP
  inclut ces champs. Le Pot. 10A reste `regression`.
- MCP (#36) : l'outil de lecture `get_changes_since(since)` expose les franchissements
  de seuils de la watchlist (libellé de z, signe de marge, tendance, tier) depuis une
  date, à partir des photos quotidiennes enregistrées par `watchlist.run`. Il est
  disponible en mode lecture seule : le journal est une donnée dérivée, comme le cache.
- MCP (#37) : l'outil de lecture `review_thesis(ticker)` confronte une thèse enregistrée
  aux données actuelles. Il renvoie un prompt — thèse, points de contrôle **ouverts**
  avec leur `id`, métriques actuelles, franchissements et écarts depuis le jour de la
  dernière révision — que l'IA déroule en un verdict par point (tenu / en dérive /
  invalidé), puis en gestes proposés (`update_checkpoint`, `add_checkpoint`,
  `save_thesis` pour ajouter une section `## Revue du AAAA-MM-JJ` en fin de document).
  L'outil n'écrit rien et reste disponible en mode lecture seule. Sans photo de
  valorisation, le prompt dit « aucun historique » et n'invente aucun chiffre.
- MCP (#39) : l'outil de lecture `get_price_chart(ticker, years, points,
  series, regression)` renvoie un graphe compact — cours décimé, droite
  d'Obole et bandes ±1σ/±2σ, moyennes mobiles et statistiques de la droite —
  sans les ~200 Ko de `get_stock_analysis(view="full")` et avec la droite que
  ce dernier n'expose pas. `points` est borné par `config.MCP_CHART_MIN_POINTS`
  / `MCP_CHART_MAX_POINTS` ; `series` distingue le brut (valorisation) de
  l'ajusté (performance) ; `regression` choisit la fenêtre d'ajustement
  (`window`, `reference`, `full`). En `reference` sans référence persistée,
  une financière ajuste sur **30 ans** (règle non synchronisée) ; la watchlist
  et le prix juste restent sur `reference_window` (référence persistée, sinon
  20 ans pour toutes), et `watch.ref_stats` n'est calculé que si une référence
  est persistée. Lecture seule.
- MCP (#40) : l'outil de lecture `get_regression_windows(ticker, series)` rejoue
  côté serveur la table « monde de Markovitz » de la Valorisation : la fenêtre
  `Réf.` (référence persistée sinon 20 ans, via `reference_window`) puis les
  fenêtres de `config.MARKOWITZ_TABLE_WINDOWS` (`1A`, `5A`, `10A`, `20A`, `MAX`),
  sur la série `raw` (défaut, valorisation) ou `adjusted` (performance). Chaque
  ligne porte σ, z, pente, la droite au dernier cours, les potentiels 5/10 ans,
  R² et la confiance `1 − R²` ; une fenêtre trop courte reste **présente** avec
  `error` et des mesures `null`. Le calcul porte sur la pleine résolution (la
  table JS, elle, travaille sur la série décimée). Lecture seule.
- Performance comparée des indices (#53) :
  `GET /api/indices/categories/<id>/performance` renvoie `category_id`, `name`,
  `start`, `end`, `dates`, `series` (`index_id`, `name`, `values` base 100 au
  début commun, arrondis à 4 décimales), `benchmark` (`ticker`, `label`,
  `values`) ou `null`, `horizons`, `perf` (`cagr`, `gap_pts`, `level` par
  horizon), `benchmark_perf`, `median`, `errors` et `warnings`. Les CAGR, la
  médiane, les écarts et les intensités sont calculés sur la pleine résolution
  dans la fenêtre commune, au dernier jour commun (un horizon non couvert vaut
  `null`, donc « — ») ; le CAC 40 est exclu de la médiane et reste neutre.
  Un indice en erreur ou un benchmark indisponible n'empêche pas le reste.
- `GET /api/stock` expose `watch.ref_stats` (`start`, `end`, `n_points`, `a`, `b`, `sigma`,
  `line`, `z`, `ecart_type_pct`, `trend_gap_pct`, `pente_pct`) : `a`/`b`/`sigma` permettent
  au front de retracer exactement la droite persistée quand la fenêtre affichée est la
  référence.
- Dividende « en vigueur » (#52) : `fundamentals.dividend` porte `yield_pct` (dividende
  en vigueur au dernier cours ÷ dernier cours brut × 100, arrondi à 2 décimales — plus
  lu de `identity.dividend_yield`), `events` (versements bruts date → montant, pour la
  carte Versements), `marks` (dict date → `acompte`/`exceptionnel`), `rhythm_alerts`
  (dates ISO des versements récents au rythme suspect) et `cadence` (int). Les séries
  `chart.div_yield` / `chart.sh_yield`, le Résumé, la calculatrice
  (`fundamentals.valuation_calc.dividend_yield`), le portefeuille (`dps_ttm`) et
  `get_stock_analysis` partagent la même règle `engine/dividends.py`. Aucun outil MCP
  n'écrit les marques ; les champs sont lus dans le payload sérialisé.
- `GET /api/stock/<ticker>` et `GET /api/index/<id>` portent `chart.risk` (#33), un
  objet à quatre clés : `drawdown_pct` et `vol_pct` (listes alignées 1:1 sur
  `chart.dates`, même longueur), `vol_threshold_pct` (float ou `null`) et `now`
  (sept scalaires : `drawdown_pct`, `peak_date`, `vol_pct`, `vol_percentile`,
  `bench_vol_pct`, `mom_12_1_pct`, `bench_mom_12_1_pct`). Les séries sont
  calculées sur la pleine résolution ajustée (série du panier pour un indice),
  puis décimées ; le 12-1 est mesuré sur les cours bruts (pour un panier, une
  seconde série chaînée sur les cours bruts des membres). Le benchmark est
  `^FCHI`, lu via `data/` (cache TTL) ; un benchmark indisponible laisse ses
  deux champs à `None`, sans erreur.
  `chart.risk` est absent quand `include_chart=False` (outils MCP en `summary`).
  `/api/meta` expose le bloc `risk` (`vol_window`, `vol_anomaly_pctile`,
  `vol_min_points`, `mom_lookback`, `mom_skip`, `benchmark`, `default_years`) et
  `chart_heights.risk` ; aucun seuil littéral dans `risk.js`.
- Fiche résumée (#41) : `GET /api/stock/<t>` et l'outil MCP `get_stock_analysis`
  portent `market` et `risk_now` dans les **deux** vues (`summary` et `full`).
  `market` donne, pour chaque multiple disponible (`p_fcf`, `p_s`, `p_b`,
  `div_yield`, `sh_yield`), les clés `now`, `median_10y`, `min_10y`, `max_10y`,
  `percentile_10y` et `as_of`, calculées sur les séries **pleine résolution**
  (`config.MARKET_STATS_YEARS` = 10 ans ; `percentile_10y` = part des valeurs de
  la fenêtre ≤ la valeur actuelle, 0-100) ; une série absente n'a pas de clé, un
  `NaN`/`inf` est ignoré. Les `p_*` sont des multiples, `div_yield`/`sh_yield` des
  pourcentages ; un centile haut signifie « cher » pour les premiers et « rendement
  élevé » pour les seconds ; `now` est au cours du jour, `as_of` en donne la date. `risk_now` est l'instantané `chart.risk.now` (mêmes sept
  scalaires, un seul chemin de calcul, benchmark indisponible → `bench_*` à
  `null`). `regression` ajoute `raw` (valorisation, cours bruts) et `adjusted`
  (performance, dividendes réinvestis), chacun portant `a`, `b`, `sigma`, `start`,
  `end`, `n_points`, `line_now`, `plus1`, `minus1`, `plus2`, `minus2` et
  `slope_pct` — bandes au dernier cours `line_now·e^{±kσ}` — sans retirer
  `perf_annual_raw`, `start`, `end`, `n_points`. En `summary` seulement,
  `fundamentals.manual_entries` (saisies brutes) est omis, `manual_years` et
  `esef_years` restent ; `chart` garde exactement sa forme en `full`.

## MCP

Surface IA en **stdio** (`mcp/server.py`), second point d'entrée vers `services/`.
Les outils vivent dans `mcp/tools/` (leur docstring est la documentation lue par
l'IA) et suivent les mêmes règles que l'API ; le mode `--read-only` masque les
outils d'écriture.

### Surface par famille

Une ligne par outil ; `lecture` désigne un outil disponible aussi en mode
`--read-only`, `écriture` un outil masqué dans ce mode (chaque écriture snapshot
la base avant de s'exécuter).

| Famille | Outil | Accès |
|---|---|---|
| Socle | `obole_status` | lecture |
| Analyse & ratio | `get_stock_analysis` | lecture |
| Analyse & ratio | `get_ratio_analysis` | lecture |
| Analyse & ratio | `get_index_analysis` | lecture |
| Recherche & screener | `search_tickers` | lecture |
| Recherche & screener | `screen_french_stocks` | lecture |
| Cours & régression | `get_price_chart` | lecture |
| Cours & régression | `get_regression_windows` | lecture |
| Cours & régression | `measure_between` | lecture |
| Méthode | `get_method_reference` | lecture |
| Journal & événements | `get_changes_since` | lecture |
| Journal & événements | `review_thesis` | lecture |
| Journal & événements | `list_events` | lecture |
| Journal & événements | `get_saved_valuation` | lecture |
| Journal & événements | `refresh_ticker` | lecture |
| Journal & événements | `add_event` | écriture |
| Journal & événements | `delete_event` | écriture |
| Thèse & points de contrôle | `write_thesis` | lecture |
| Thèse & points de contrôle | `get_thesis` | lecture |
| Thèse & points de contrôle | `list_theses` | lecture |
| Thèse & points de contrôle | `list_checkpoints` | lecture |
| Thèse & points de contrôle | `save_thesis` | écriture |
| Thèse & points de contrôle | `delete_thesis` | écriture |
| Thèse & points de contrôle | `add_checkpoint` | écriture |
| Thèse & points de contrôle | `update_checkpoint` | écriture |
| Thèse & points de contrôle | `delete_checkpoint` | écriture |
| Résultats d'entreprise | `get_company_sources` | lecture |
| Résultats d'entreprise | `list_earnings_reports` | lecture |
| Résultats d'entreprise | `get_earnings_report` | lecture |
| Résultats d'entreprise | `save_earnings_report` | écriture |
| Résultats d'entreprise | `delete_earnings_report` | écriture |
| Comptes officiels | `get_official_accounts` | lecture |
| Watchlist | `get_watchlist` | lecture |
| Watchlist | `rank_watchlist` | lecture |
| Watchlist | `add_to_watchlist` | écriture |
| Watchlist | `remove_from_watchlist` | écriture |
| Portefeuille | `get_portfolio_summary` | lecture |
| Portefeuille | `get_portfolio_performance` | lecture |
| Portefeuille | `get_portfolio_dividends` | lecture |
| Portefeuille | `get_portfolio_risk` | lecture |
| Portefeuille | `get_holding_performance` | lecture |
| Portefeuille | `test_portfolio_correlation` | lecture |
| Portefeuille | `list_accounts` | lecture |
| Portefeuille | `list_transactions` | lecture |
| Portefeuille | `list_dividends` | lecture |
| Portefeuille | `list_positions` | lecture |
| Portefeuille | `list_portfolio_tags` | lecture |
| Portefeuille | `create_account` | écriture |
| Portefeuille | `delete_account` | écriture |
| Portefeuille | `add_transaction` | écriture |
| Portefeuille | `update_transaction` | écriture |
| Portefeuille | `delete_transaction` | écriture |
| Portefeuille | `add_dividend` | écriture |
| Portefeuille | `update_dividend` | écriture |
| Portefeuille | `delete_dividend` | écriture |
| Indices | `list_indices` | lecture |
| Indices | `create_index` | écriture |
| Indices | `update_index` | écriture |
| Indices | `delete_index` | écriture |
| Indices | `create_index_category` | écriture |
| Indices | `delete_index_category` | écriture |
| Indices | `add_tickers_to_index` | écriture |
| Indices | `remove_tickers_from_index` | écriture |
| Import CSV | `propose_import` | écriture (brouillon) |

### Contrats détaillés

Depuis #43, l'IA peut annoter les graphes et lire la valorisation enregistrée :

- `list_events(kind, ref)`, `add_event(kind, ref, date, label, description?)` et
  `delete_event(event_id)` posent des annotations datées sur un titre, un ratio
  (`ref="A/B"`, ex. `"CW8.PA/RI.PA"`) ou un indice. La normalisation de la cible
  vit dans `services/events.py`, partagée avec la route : un événement créé par
  l'IA apparaît sur le graphe du front. `add_event`/`delete_event` sont des
  écritures (snapshot de la base, masqués en lecture seule) ;
- `get_saved_valuation(ticker)` lit le prix juste enregistré
  (`{"saved": {...}}`, ou `{"saved": null}`) sans jamais l'écrire : le prix juste
  et la référence restent des jugements humains réglés dans le front ;
- `refresh_ticker(ticker)` purge le cache du titre puis relit la fiche
  (`ticker`, `last_price`, `last_date`). Il ne touche qu'à une donnée dérivée
  (le cache) : il reste disponible en lecture seule et hors `WRITE_TOOLS`.

Depuis #38, quatre **prompts** — du texte, aucun appel LLM — exposent les routines
de la méthode « droite d'Obole » :

- `revue_hebdo` : rafraîchissement des titres suivis dont le cache est vieux
  (`refresh_ticker`) et annotations récentes (`list_events`), puis changements
  de la semaine (`get_changes_since` sur 7 jours), revue de thèse
  (`review_thesis`) de chaque titre qui a un événement et une thèse, puis
  classement de la watchlist par marge de sécurité, marges faibles ou négatives
  **et**, séparément, cours proches de la droite (la marge ne coïncide pas avec
  l'écart à la droite) ; thèses à relire, points de contrôle ouverts, puis
  synthèse en actions possibles (sans décider à la place de l'utilisateur) ;
- `nouveau_titre` : analyse (`get_stock_analysis`, blocs `market`, `risk_now` et
  `regression`), graphe compact (`get_price_chart`), robustesse de la décote sur
  plusieurs fenêtres (`get_regression_windows`), lecture méthode (z,
  écart-type, potentiels, tendance, qualité, type d'entreprise), thèse et
  proposition argumentée de tier ;
- `arbitrage` : deux analyses et un ratio ; mesure des deux titres sur une
  **même période** (`measure_between`) ; la marge de sécurité n'est comparée que
  si les titres sont suivis (`rank_watchlist`), sinon prix juste et cours sont
  seuls confrontés — sans calcul de marge ni conseil personnalisé ;
- `resume_resultats(ticker)` : la consigne d'analyse d'une publication de
  résultats (#46). L'IA y joue un **analyste sell-side spécialiste du secteur**
  (secteur et industrie lus de l'identité). Elle cite la société (nom, site IR,
  ISIN, LEI), la dernière et la prochaine échéance et la dernière fiche
  enregistrée (période et extrait, qui ouvre « Ce qui a changé »). Le matériau
  principal est la **transcription** de la conférence, servie par le MCP
  Equibles côté agent (symbole `MIC:TICKER` hors US, ticker nu pour les
  États-Unis ; procédure outillée ; repli sur la transcription collée par
  l'utilisateur, sinon la page equibles.com du titre), le communiqué et la
  présentation font foi pour les chiffres, le dépôt réglementé sert à vérifier.
  Une transcription Equibles est enregistrée de type `transcription` avec
  l'URL « Listen and read » de l'événement. La structure suit le métier :
  synthèse exécutive, chiffres clés, analyse par pôle, blocs du secteur
  (**financier** : qualité d'actifs, CET1, liquidité ; **industriel** : marges,
  free cash flow, dette, selon `identity.kind`), guidance et stratégie, Q&A,
  points de vigilance. Règles : aucun chiffre inventé, sources listées en fin,
  « sans communiqué ni transcription, n'appelle pas `save_earnings_report` ». Elle est
  produite par `services/earnings.build_prompt` : la route
  `GET /api/earnings/<ticker>/prompt` sert **le même texte**, vérifié par test.

Chaque prompt ouvre sur une invitation à appeler `get_method_reference` quand
l'IA doit expliquer un libellé, une couleur ou un seuil. Les prompts citent les
noms d'outils entre backticks ; un test vérifie que chacun est réellement
enregistré en mode nominal. Un ticker vide, invalide ou répété est refusé par
une erreur MCP au message lisible.

- MCP (#42) : l'outil de lecture `measure_between(ticker, start, end?, series)`
  mesure un titre entre deux dates — variation, durée, CAGR (masqué sous un an),
  pire repli pic→creux avec ses dates, hausse nécessaire pour revenir au départ
  sur une chute, extrêmes de l'intervalle et positions σ des deux bornes. Les
  bornes s'ancrent sur les séances ; la performance se lit en total-return
  (`adjusted`, défaut), la valorisation (`z_start`/`z_end`) toujours sur les
  cours bruts de la fenêtre de référence — extrapolée et signalée par `z_note`
  si une borne la précède, ou absente avec une note si la droite est
  inexploitable. Disponible en mode lecture seule.
Depuis #44, la lecture du portefeuille couvre ses trois pages et les indices se
modifient membre par membre :

- `get_portfolio_performance`, `get_portfolio_dividends` et
  `get_holding_performance` servent les mêmes payloads que
  `GET /api/portfolio/performance`, `/dividend-metrics` et `/security` en
  `view="full"`. En `view="summary"` (défaut), toute liste de plus de
  `config.MCP_SUMMARY_MAX_LIST` (400) éléments est remplacée par
  `{"omitted": true, "length": n}`. Pour `get_holding_performance`, `chart` et
  `benchmark_curve` sont **toujours** remplacés en `summary`, même sous 400
  points (exigence 4.3 : la courbe n'est servie qu'en `full`) ; l'outil y ajoute
  un bloc `summary` (perf cumulée titre/benchmark ancrée au premier point
  commun, dates, CAGR si ≥ 1 an).
- `add_tickers_to_index` et `remove_tickers_from_index` modifient la composition
  d'un indice sans réécrire la liste complète, via le même cas d'usage que
  `update_index`. Retirer un ticker absent ou vider l'indice échoue
  (`ToolError`) ; ce sont des outils d'écriture, masqués en mode lecture seule.

- MCP (#45) : l'outil de lecture `get_method_reference()` expose la grille de la
  méthode — labels (distance σ, écart-type, performance, potentiel, qualité, β,
  ρ) avec leur polarité, seuils de ratios, fenêtres de régression
  (`reg_years_default`/`reg_years_financial`), horizons de potentiel, fenêtres
  de la table Markovitz, fenêtres **réglées** des moyennes mobiles et un
  glossaire des termes. Il lit `services.meta.meta_payload()` — le même payload
  que `/api/meta`, dont la construction a été extraite de la route — et
  `services.meta.ma_windows()` pour les réglages persistés : aucun seuil n'est
  dupliqué. Lecture seule, disponible dans tous les modes.

- MCP (#46) : cinq outils de résultats d'entreprise. `get_company_sources(ticker)`
  lit le site IR, l'ISIN et le LEI saisis dans la fiche ; `list_earnings_reports`
  liste les périodes **sans contenu** ; `get_earnings_report(ticker, period)`
  relit une fiche complète. `save_earnings_report(ticker, period, published_on,
  content, sources)` fait un **upsert sur `(ticker, période)`** (période
  normalisée FY/H1/H2/Q1..Q4 + année) et refuse période invalide, contenu vide,
  sources vides, type hors liste et URL non http(s) ; `delete_earnings_report`
  écrit aussi (snapshot de la base, masqués en lecture seule). Les sources de la
  société ne sont **pas** exposées en écriture MCP : c'est un jugement humain
  saisi dans le front.

- Comptes officiels ESEF (#50) : `GET /api/esef/status` renvoie un objet aux clés
  `covered_tickers`, `filings_by_status`, `last_run`, `last_summary` et `recent_errors` — nombre de valeurs ayant au
  moins un dépôt `ok`, compteurs par statut (`ok`/`not_esef`/`not_annual`/`error`),
  horodatage ISO de la dernière exécution du collecteur (résumé chiffré dans
  `last_summary`, ou à défaut dépôt le plus récemment traité) et au plus 20 erreurs
  récentes avec `ticker`, `file_id`, `message` et `processed_at`.
  `GET /api/esef/<ticker>?version=latest|reported` renvoie les clés `ticker`, `version`,
  `kind`, `profile`, `currency`, `years`, `metrics_by_year` et `filings` :
  `metrics_by_year` associe chaque exercice (clé texte) aux
  métriques canoniques après correspondance, `filings` liste les dépôts officiels du
  ticker. `version="latest"` lit le dépôt `ok` le plus récent par fait, `version=
  "reported"` celui dont l'exercice est celui du fait ; une version ou un ticker invalide
  renvoie 422, un ticker sans dépôt renvoie des listes vides (jamais 404). L'outil MCP
  `get_official_accounts(ticker, version="latest")` (famille « Comptes officiels », lecture
  seule, disponible en mode `--read-only`) sert exactement le même payload ; sa docstring
  rappelle la source DILA/AMF et que CET1, Solvabilité II et EBITDA ne figurent pas dans
  l'ESEF. `GET /api/stock/<t>` et l'outil `get_stock_analysis` exposent
  `fundamentals.esef_years` (liste triée des exercices issus des comptes officiels) dans
  les deux vues `summary` et `full`.
