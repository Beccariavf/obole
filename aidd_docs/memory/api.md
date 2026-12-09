# API

La surface HTTP : son style, ses ressources et ses contrats.

## Style

- REST JSON, FastAPI ; `api/app.py` **expose ~83 routes** et sert aussi le front.
- Base `/api` ; routes **fines** : elles valident et délèguent à `services/`, jamais à
  `engine/` directement.
- Assets statiques servis par `api/static_files.py` avec un hash de contenu
  (`/static/x.js?v=<hash>`) : cache immuable pour une URL versionnée, `no-cache` sinon.

## Resources

- Analyse : stock, ratio, recherche, refresh.
- Indices personnalisés (catégories + compositions), événements, saisie manuelle.
- Imports pilotés : `GET/POST/DELETE /api/imports` — l'IA ne crée qu'un brouillon, seule
  une route REST applique (jamais un outil MCP).
- Screener de l'univers français.
- Watchlist (#25) : `GET /api/watchlist`, `PUT`/`DELETE` sur `api/watchlist/items/<ticker>`,
  `PUT`/`DELETE` sur `api/watchlist/ref/<ticker>`, `POST /api/watchlist/run`. `GET /api/stock`
  porte un bloc `watch` (tier, référence, stats) ajouté par la route, et `/api/meta`
  expose `watch` (tiers, points minimum d'une référence, plafond).
- Paramètres, sauvegarde/restauration, santé.

## Contracts

- `/api/meta` sérialise les seuils de `config.py` : **source unique** consommée par le
  front au démarrage. Aucun seuil littéral côté JS. La table Markovitz y lit ses
  fenêtres (`markowitz.table_windows`). Le graphe « Prix et valorisation » (#34) y lit
  `valuation_chart` (`years`, `fan_growth_span`, `fan_multiple_span`, `y_cap`,
  `gap_ratio_limit`).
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
- `GET /api/stock` expose `watch.ref_stats` (`start`, `end`, `n_points`, `a`, `b`, `sigma`,
  `line`, `z`, `ecart_type_pct`, `trend_gap_pct`, `pente_pct`) : `a`/`b`/`sigma` permettent
  au front de retracer exactement la droite persistée quand la fenêtre affichée est la
  référence.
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

## MCP

Surface IA en **stdio** (`mcp/server.py`), second point d'entrée vers `services/`.
Les outils vivent dans `mcp/tools/` (leur docstring est la documentation lue par
l'IA) et suivent les mêmes règles que l'API ; le mode `--read-only` masque les
outils d'écriture.

Depuis #38, trois **prompts** — du texte, aucun appel LLM — exposent les routines
de la méthode « droite d'Obole » :

- `revue_hebdo` : changements de la semaine (`get_changes_since` sur 7 jours),
  revue de thèse (`review_thesis`) de chaque titre qui a un événement et une
  thèse, puis classement de la watchlist par marge de sécurité, marges faibles
  ou négatives **et**, séparément, cours proches de la droite (la marge ne
  coïncide pas avec l'écart à la droite) ; thèses à relire, points de contrôle
  ouverts, puis synthèse en actions possibles (sans décider à la place de
  l'utilisateur) ;
- `nouveau_titre` : analyse, lecture méthode (z, écart-type, potentiels,
  tendance, qualité, type d'entreprise), thèse et proposition argumentée de tier ;
- `arbitrage` : deux analyses et un ratio ; la marge de sécurité n'est comparée
  que si les titres sont suivis (`rank_watchlist`), sinon prix juste et cours sont
  seuls confrontés — sans calcul de marge ni conseil personnalisé.

Les prompts citent les noms d'outils entre backticks ; un test vérifie que
chacun est réellement enregistré en mode nominal. Un ticker vide, invalide ou
répété est refusé par une erreur MCP au message lisible.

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
