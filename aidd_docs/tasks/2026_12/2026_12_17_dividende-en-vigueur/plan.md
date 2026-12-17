# Plan — #52 Rendement du dividende « en vigueur » (sans pics de calendrier)

Exécuté avec le skill **aidd-orchestrator:01-sdlc**, en mode autonome. Le cadrage et le
plan ci-dessous sont validés par l'utilisateur (règle prototypée et mesurée sur 20
valeurs du CAC 40).

## Problème

Le rendement = somme des versements des 365 derniers jours / cours. Cela crée des pics
quand la date de versement glisse (L'Oréal 07/2020 → 04/2021), des creux à 0 quand
l'écart dépasse 365 j (ACA 05/2021 → 05/2022), et additionne deux exercices au passage à
l'acompte (ACA 2026 : 11,4 % au lieu de ~7,6 %). Mesure du prototype sur 20 valeurs du
CAC 40 : 241 pics/creux avec l'ancienne règle, 4 avec la nouvelle.

## Critères d'acceptation

1. Le rendement du dividende (graphe `div_yield`), le Shareholder Yield (`sh_yield`), la
   ligne « Yield (TTM) » du Résumé et de la section Dividende (`dividend.yield_pct`), la
   calculatrice (`valuation_calc.dividend_yield`) et le portefeuille (`dps_ttm`) passent
   tous par la même règle « dividende en vigueur ». Un seul chemin de calcul dans
   `engine/dividends.py`.
2. `identity.dividend_yield` n'alimente plus `yield_pct` : `yield_pct` = dividende en
   vigueur au dernier cours / dernier cours brut × 100, arrondi à 2 décimales. Payout et
   dernier versement restent lus de l'identité.
3. L'utilisateur peut marquer un versement précis (ticker + date de détachement) comme
   acompte ou exceptionnel, ou retirer la marque. Persisté en base (donnée utilisateur,
   sauvegardée/restaurée), saisi dans le front, jamais écrit par le MCP (lisible dans le
   payload).
4. Signal « rythme de versement à vérifier » exposé quand un versement des 365 derniers
   jours, non marqué, tombe à moins de `0,6 × 365 / cadence` jours du précédent. Affiché
   dans la section Dividende, à côté du moyen de marquer le versement concerné.
5. Les tests de la règle (§Validation) passent ; la calibration Pernod (`pytest -m
   network`) reste verte.
6. L'ancienne fenêtre glissante disparaît du code de production
   (`rolling_yield_series`/`ttm_per_share` supprimés ; aucun appelant résiduel).

## Conception

### Règle « dividende en vigueur » (engine, pur)

Entrée : événements `{date_iso: montant}`, marques `{date_iso: "acompte"|"exceptionnel"}`,
date `t`.

1. Les versements marqués exceptionnel sont exclus (rendement récurrent).
2. Cadence `k(année)` = mode du nombre de versements (non exceptionnels) par année
   civile, sur les 3 dernières années civiles strictement antérieures à `année`, parmi
   celles d'au plus 4 ans avant qui ont au moins un versement ; égalité → la plus petite
   valeur ; borné à [1, 4] ; aucun historique → 1. Jamais l'année en cours.
3. Si un versement marqué acompte a une date ≤ t, `k = max(k, 2)`.
4. Si le dernier versement ≤ t est un acompte marqué : valeur = somme des `k(année de
   l'acompte)` versements précédents (on garde le rendement d'avant l'acompte jusqu'au
   solde).
5. Suspension : si `t − dernier versement > 1,5 × 365 / k + 60` jours, valeur = 0 (le
   trou BCE 2020-2021 d'ACA reste visible).
6. Sinon : valeur = somme des `k` derniers versements ≤ t.
7. Rendement(t) = valeur / cours(t) × 100 ; cours nul/négatif/NaN → None. Pour le
   Shareholder Yield, ajouter les rachats par action en escalier (`extra_by_year`).

Fonctions publiques : `payment_cadence(events, year, marks=None) -> int`,
`in_force_per_share(events, at, marks=None) -> float | None`,
`in_force_yield_series(prices, events, marks=None, extra_by_year=None) -> pd.Series`,
`rhythm_alerts(events, marks=None, today=None) -> list[str]`. Performance linéaire en
nombre de séances (curseur / pré-calcul, mesurée).

### Constantes (`config.py`)

`DIVIDEND_CADENCE_YEARS = 3`, `DIVIDEND_CADENCE_LOOKBACK_YEARS = 4`,
`DIVIDEND_CADENCE_MAX = 4`, `DIVIDEND_SUSPENSION_CYCLES = 1.5`,
`DIVIDEND_SUSPENSION_MARGIN_DAYS = 60`, `DIVIDEND_RHYTHM_ALERT_CYCLE = 0.6`,
`DIVIDEND_MARK_KINDS = ("acompte", "exceptionnel")`. `DIVIDEND_MARK_KINDS` exposé dans
`/api/meta` (bloc `dividend`).

### Persistance

Table `dividend_marks(ticker TEXT, pay_date TEXT ISO, kind TEXT CHECK in kinds, created_at
TEXT, PRIMARY KEY(ticker, pay_date))`, migration `SCHEMA_VERSION` 11 → 12, helpers
`cache.get_dividend_marks`, `cache.set_dividend_mark`, `cache.delete_dividend_mark`,
registre de `data/backup.py` (archive ancienne restaurable, table absente → vide).

### Services / API

`services/analysis.py` lit les marques à la requête et les passe à l'engine ; le bloc
`fundamentals.dividend` porte en plus `marks`, `rhythm_alerts`, `cadence` (et `events`
pour la carte Versements). `services/portfolio.py` : `dps_ttm =
in_force_per_share(events, today, marks)`. Routes fines dans `services/dividend_marks.py`
et `api/app.py` : `GET /api/dividends/{ticker}/marks`,
`PUT /api/dividends/{ticker}/marks/{pay_date}`, `DELETE ...` (422 si kind ou date
invalides). Aucun outil d'écriture MCP.

### Front

Carte « Versements » : 12 derniers versements (date FR, montant, sélecteur Ordinaire /
Acompte / Exceptionnel), changement → PUT/DELETE puis rechargement de la fiche. Bandeau
neutre si `rhythm_alerts` non vide, avec le texte convenu et la ligne concernée
surlignée ; couleurs neutres/pêche, jamais bleu/rouge, pas de texte < 12 px, lisible à
390 px. Info-bulle ⓘ sous le graphe Dividend Yield expliquant la règle en une phrase.

## Validation

- Portes : `ruff check .`, `ruff format --check .`,
  `mypy src/obole/engine src/obole/services src/obole/mcp src/obole/models.py`,
  `pytest -m "not network" -q -p no:cov -p no:flask -p no:mock`,
  `cd web-tests && npm test`, puis `pytest -m network -q -p no:cov`.
- Tests engine hors ligne : L'Oréal, ACA sans/avec marque, ACA suspension, BNP,
  TotalEnergies, Pernod, cas limites (aucun versement, cours ≤ 0, fuseaux mélangés).
- Tests services/API : routes PUT/GET/DELETE, 422, marque visible dans `/api/stock/<t>`
  après écriture, migration v11→v12, sauvegarde/restauration avec et sans la table.
- Vitest pour toute logique front (formatage de l'alerte, sélecteur).
- Preuve réelle : `.venv/bin/python -c` affichant pour ACA.PA l'ancien et le nouveau
  `yield_pct` et `rhythm_alerts`, via `services` (réseau). Attendu : ≈ 3,8 % sans marque
  avec alerte `2026-10-13`.
- Docs : fiche `chantiers/52-dividende-en-vigueur.md`, ligne `CHANTIERS.md` (statut
  `en cours`), `data.md`, `api.md`, `design.md`.

## Livraison

Branche courante `feat/dividende-en-vigueur`. Commits conventionnels en français, DCO
(`git commit -s`), staging ciblé, un commit par tâche validée, trailer
`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Pousser et ouvrir une PR en
brouillon (`gh pr create --draft --base main`, template
`.github/pull_request_template.md`), corps mentionnant « Chantier #52 » et finissant par
`🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Ne jamais fusionner.
