# #47 — Calendrier : les événements à venir de mes valeurs

> **Statut :** en cours · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/calendrier` · **Taille :** ~1 session

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

- `data/yahoo.py::fetch_identity` expose déjà `next_earnings` + `next_earnings_estimated`
  (`_earnings_date`) et `ex_dividend` (`info.exDividendDate`), cachés avec l'identité.
- La date de **paiement** du dividende n'est pas lue (disponible dans `t.calendar`,
  clé `Dividend Date`, quand la source l'expose — cf. §8).
- Ces dates ne sont visibles que fiche par fiche (bande Suivi, agenda du profil). Rien ne
  les rassemble pour le portefeuille et la watchlist.
- Le rail (`web/nav.js::SPACES`) porte les espaces ; un espace est une **page** (vue sœur
  dans `.app-main`), pas une modale (`CLAUDE.md` §Coquille).

## 2. Objectif

Un espace **« Calendrier »** dans le rail qui rassemble les publications de résultats et les
dividendes du portefeuille et de la watchlist, pour ne rater aucune échéance.

## 3. Non-objectifs

- Pas de rappels personnels, pas d'AG ni de journée investisseurs, pas d'export agenda (.ics).
- Pas d'outil MCP.
- Pas de dates estimées affichées.
- Pas d'état « résumé fait / à faire » (dépend de #46, ajouté après sa fusion).

## 4. Exigences

- 4.1 **Périmètre** : lignes détenues du portefeuille (quantité > 0) ∪ watchlist ; les membres
  des indices perso en **option** (case à cocher dans la vue, paramètre de requête).
- 4.2 **Événements** : publication de résultats (uniquement si `next_earnings_estimated` n'est
  pas `True`), détachement du dividende, paiement du dividende (nouveau champ
  `dividend_date` de l'identité, lu de `t.calendar`).
- 4.3 Dividende : montant par action = dernier dividende versé (historique), marqué
  « dernier versé » ; pour une ligne détenue, montant total attendu = quantité × montant.
- 4.4 **Fenêtre** : de J − `CALENDAR_PAST_DAYS` (28) à J + `CALENDAR_FUTURE_DAYS` (180),
  constantes `config.py` exposées par `/api/meta`. Les événements passés sont marqués.
- 4.5 Route `GET /api/calendar` (service `services/calendar.py`) : liste triée
  `{date, ticker, name, kind, amount_per_share, held_qty, expected_total, currency,
  in_lists}` (`in_lists` ⊂ portefeuille, watchlist, indice). Une valeur en erreur réseau est ignorée et signalée (`warnings`), jamais
  un crash. Identité lue via le cache (pas de refetch inutile).
- 4.6 **Front** : nouvelle entrée de rail « Calendrier » (icône calendrier) entre Watchlist
  et le pied ; vue liste chronologique groupée par date (par défaut) avec bascule
  grille mensuelle ; un clic ouvre la fiche (`#TICKER/these` pour un résultat,
  `#TICKER/dividende` pour un dividende).

## 5. Critères d'acceptation

- [x] `/api/calendar` : tests du service (périmètre, filtrage des estimés, fenêtre, total attendu, erreurs).
- [x] Le champ `dividend_date` est lu sans casser les identités déjà en cache.
- [x] Rail : l'entrée existe, s'active, respecte les règles de la coquille (page, pas de croix, Échap).
- [x] Liste et grille rendent les mêmes événements ; clic ouvre la bonne section.
- [x] Portes : ruff, format, mypy, pytest hors réseau, Vitest (dont `nav.test.js`), e2e verts.

## 6. Invariants préservés

- Couches à sens unique ; aucun seuil littéral côté JS (fenêtres via `/api/meta`).
- Calibration Pernod non touchée (🟢). Bleu = bien / rouge = mal ; aucune couleur de jugement ici.

## 7. Jalons

- **J1** — Données + service + route + meta.
- **J2** — Espace front (rail, liste, grille, navigation) + e2e.

## 8. Note de reprise

- Brainstorm approuvé le 2026-12-11. Exécution déléguée à OpenCode (orchestration).
- **J1 livré** : `Identity.dividend_date` (lu une seule fois via `t.calendar`, sans
  invalidation du cache), `services/calendar.py::build`, `GET /api/calendar`,
  bloc `calendar` de `/api/meta`. Tests `tests/test_calendar.py`.
- **J2 livré** : `web/calendar.js` (mixin + helpers purs), entrée de rail après
  Watchlist, vue `.app-view.view-calendar` (liste par défaut, grille mensuelle,
  case « Inclure mes indices »), e2e `web-tests/e2e/calendrier.spec.js`.
- Portes vertes : ruff, format, mypy, pytest hors réseau, Vitest, e2e.
- **Limite de source (paiement)** : `t.calendar["Dividend Date"]` est absent chez
  yfinance 0.2.66 pour la plupart des valeurs européennes (RI.PA, AI.PA, TTE.PA…) —
  le chemin `dividend_payment` ne se matérialise donc que pour les titres qui
  l'exposent (US notamment). Le détachement, lui, reste servi partout. Pas de test
  réseau requis (impact Pernod 🟢) ; la preuve réelle ne montre que `ex_dividend`
  et `earnings` sur RI.PA. Un substitut `Ex-Dividend Date` serait sémantiquement
  faux et n'a pas été retenu.
- **Identité muette** : `fetch_identity` ne lève pas sur une panne réseau ; le
  service traduit l'identité squelettique (`model_version == 0`, ni nom ni devise)
  en `warning` par ticker, et le ticker est ignoré.
- **Échec transitoire de `t.calendar`** : si `info` répond mais que l'agenda échoue,
  l'identité est cachée avec `dividend_date=None` pour 7 jours, sans warning — même
  limite assumée ; le détachement et le résultat restent servis.
- **Première ouverture à froid** : les identités sont lues séquentiellement (TTL
  7 jours, cache partagé avec la watchlist et le portefeuille) ; un périmètre large
  jamais analysé peut coûter plusieurs dizaines de secondes la première fois.
- Suite : état « résumé fait / à faire » sur les résultats passés, une fois #46 fusionné.
  Promotion de la PR brouillon laissée à l'utilisateur.
