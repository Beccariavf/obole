"""Outils MCP du portefeuille (comptes, transactions, dividendes, positions, résumé).

Délègue à `services/portfolio.py` — le point d'entrée **partagé API ↔ MCP** du
domaine : les deux transports consomment les mêmes cas d'usage, donc la même
validation (la couche `mcp/` ne peut pas importer `api/`).

Les erreurs sont **typées** côté service et traduites en `ToolError` :

- `portfolio_data.NotFoundError` -> ressource absente (compte, transaction,
  dividende) ;
- `ValueError` -> entrée invalide (date, sens, quantité, devise…).

Les payloads de lecture passent par `services/serialize`
(`portfolio_positions_to_list`, `portfolio_summary_to_dict`) : ils sont
**identiques** à ceux servis par l'API HTTP (garantie de parité outil ↔ route).

C'est la brique **MCP-B** du PRD §12.2 (famille 2) : l'IA extrait les lignes d'un
document fourni par l'utilisateur et les **importe** ici, une opération à la
fois. Le serveur ne parse aucun document : c'est l'IA qui structure.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from obole import config
from obole.data import portfolio as portfolio_data
from obole.data import yahoo
from obole.mcp.tools._shared import compact_long_lists, validate_view
from obole.services import portfolio as portfolio_service
from obole.services import serialize


def list_accounts() -> list[dict]:
    """Liste les comptes du portefeuille (triés par nom).

    Un portefeuille se compose de plusieurs **comptes** (ex. « PEA », « CTO »).
    Toute transaction ou dividende est rattaché à un compte : c'est le prérequis
    de tout import.

    Returns:
        Liste de `{"id", "name", "currency"}`. Identique à
        `GET /api/portfolio/accounts`.
    """
    return portfolio_service.accounts()


def create_account(name: str, currency: str | None = None) -> dict:
    """Crée un compte de portefeuille.

    Args:
        name: nom du compte (non vide, ex. `"PEA"`).
        currency: devise du compte. **Mono-devise EUR** (fiche #17 §3) : seul
            `"EUR"` (ou null) est accepté, toute autre devise est refusée.

    Returns:
        `{"status": "ok", "id": int}`. Identique à `POST /api/portfolio/accounts`.

    Raises:
        ToolError: nom vide ou devise non supportée.
    """
    try:
        account_id = portfolio_service.create_account(name, currency)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "ok", "id": account_id}


def delete_account(account_id: int) -> dict:
    """Supprime un compte ET ses transactions et dividendes (cascade).

    ⚠️ **Destructif, sans confirmation** : les transactions et dividendes du
    compte sont définitivement supprimés.

    Args:
        account_id: identifiant du compte (voir `list_accounts`).

    Returns:
        `{"status": "deleted", "id": int}`. Identique à
        `DELETE /api/portfolio/accounts/{account_id}`.

    Raises:
        ToolError: compte inconnu.
    """
    try:
        portfolio_service.delete_account(account_id)
    except portfolio_data.NotFoundError as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "deleted", "id": account_id}


def list_transactions(account_id: int | None = None, tag: str | None = None) -> list[dict]:
    """Liste les transactions, éventuellement filtrées par compte et/ou étiquette.

    Args:
        account_id: compte à filtrer ; `null` (défaut) = tous les comptes.
        tag: étiquette à filtrer (#17.6) ; `null` (défaut) = toutes les
            étiquettes. Un « portefeuille virtuel » est l'ensemble des
            transactions portant une même étiquette (ex. « Actions dividende »).

    Returns:
        Liste de transactions (triées par date), chacune portant `id`,
        `account_id`, `ticker`, `side` (`"buy"`/`"sell"`), `trade_date`,
        `quantity`, `price`, `fees`, `currency`, `note`, `tag`. Identique à
        `GET /api/portfolio/transactions`.
    """
    return portfolio_service.transactions(account_id, tag)


def add_transaction(
    account_id: int,
    ticker: str,
    side: str,
    trade_date: str,
    quantity: float,
    price: float,
    fees: float = 0.0,
    currency: str | None = None,
    note: str | None = None,
    tag: str | None = None,
) -> dict:
    """Ajoute une transaction (achat ou vente) au portefeuille.

    Les transactions sont la **source de vérité** : les positions en sont
    recalculées, jamais saisies. L'entrée est **hostile par défaut** (elle vient
    de l'IA) : chaque champ est validé avant persistance.

    Args:
        account_id: compte d'accueil (voir `list_accounts`) — doit exister.
        ticker: symbole Yahoo de l'entreprise (ex. `"RI.PA"`), normalisé en
            majuscules.
        side: sens de l'opération, `"buy"` ou `"sell"`.
        trade_date: date de l'opération au format ISO `AAAA-MM-JJ`.
        quantity: nombre de titres, **strictement positif**.
        price: prix unitaire, **positif ou nul**.
        fees: frais de courtage, positifs ou nuls (défaut 0).
        currency: devise — mono-devise EUR, seul `"EUR"` (ou null) est accepté.
        note: commentaire libre optionnel.
        tag: étiquette libre optionnelle (#17.6) qui rattache la transaction à un
            **portefeuille virtuel** (ex. `"Actions dividende"`). Longueur bornée,
            `null` = sans étiquette.

    Returns:
        `{"status": "ok", "id": int}`. Identique à
        `POST /api/portfolio/transactions`.

    Raises:
        ToolError: compte inconnu, date/sens/devise invalide, quantité non
            positive, prix ou frais négatif, étiquette invalide.
    """
    try:
        tx_id = portfolio_service.add_transaction(
            account_id=account_id,
            ticker=ticker,
            side=side,
            trade_date=trade_date,
            quantity=quantity,
            price=price,
            fees=fees,
            currency=currency,
            note=note,
            tag=tag,
        )
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "ok", "id": tx_id}


def update_transaction(
    tx_id: int,
    account_id: int,
    ticker: str,
    side: str,
    trade_date: str,
    quantity: float,
    price: float,
    fees: float = 0.0,
    currency: str | None = None,
    note: str | None = None,
    tag: str | None = None,
) -> dict:
    """Remplace une transaction existante (tous les champs).

    La transaction est **entièrement** remplacée : fournir tous les champs, pas
    seulement ceux qui changent.

    Args:
        tx_id: identifiant de la transaction à modifier (voir `list_transactions`).
        account_id: compte d'accueil.
        ticker: symbole Yahoo.
        side: `"buy"` ou `"sell"`.
        trade_date: date ISO `AAAA-MM-JJ`.
        quantity: nombre de titres, strictement positif.
        price: prix unitaire, positif ou nul.
        fees: frais de courtage, positifs ou nuls.
        currency: devise (mono-devise EUR).
        note: commentaire libre optionnel.
        tag: étiquette libre optionnelle (#17.6), `null` = sans étiquette.

    Returns:
        `{"status": "ok", "id": int}`. Identique à
        `PUT /api/portfolio/transactions/{tx_id}`.

    Raises:
        ToolError: transaction inconnue, compte inconnu, ou champ invalide.
    """
    try:
        portfolio_service.update_transaction(
            tx_id,
            account_id=account_id,
            ticker=ticker,
            side=side,
            trade_date=trade_date,
            quantity=quantity,
            price=price,
            fees=fees,
            currency=currency,
            note=note,
            tag=tag,
        )
    except portfolio_data.NotFoundError as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "ok", "id": tx_id}


def delete_transaction(tx_id: int) -> dict:
    """Supprime une transaction.

    Args:
        tx_id: identifiant de la transaction (voir `list_transactions`).

    Returns:
        `{"status": "deleted", "id": int}`. Identique à
        `DELETE /api/portfolio/transactions/{tx_id}`.

    Raises:
        ToolError: transaction inconnue.
    """
    try:
        portfolio_service.delete_transaction(tx_id)
    except portfolio_data.NotFoundError as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "deleted", "id": tx_id}


def list_dividends(account_id: int | None = None) -> list[dict]:
    """Liste les dividendes, éventuellement filtrés par compte.

    Args:
        account_id: compte à filtrer ; `null` (défaut) = tous les comptes.

    Returns:
        Liste de dividendes (triés par date), chacun portant `id`, `account_id`,
        `ticker`, `pay_date`, `amount`, `status` (`"proposed"`/`"confirmed"`),
        `source` (`"manual"`/`"yahoo"`). Identique à
        `GET /api/portfolio/dividends`.
    """
    return portfolio_service.dividends(account_id)


def add_dividend(
    account_id: int,
    ticker: str,
    pay_date: str,
    amount: float,
    status: str = "confirmed",
    source: str = "manual",
) -> dict:
    """Ajoute un dividende perçu (ou annoncé) à un compte.

    Args:
        account_id: compte d'accueil — doit exister.
        ticker: symbole Yahoo (ex. `"RI.PA"`).
        pay_date: date de versement au format ISO `AAAA-MM-JJ`.
        amount: montant total encaissé, **positif ou nul**.
        status: `"proposed"` (annoncé) ou `"confirmed"` (versé, défaut).
        source: `"manual"` (saisi, défaut) ou `"yahoo"` (détecté).

    Returns:
        `{"status": "ok", "id": int}`. Identique à `POST /api/portfolio/dividends`.

    Raises:
        ToolError: compte inconnu, date invalide, montant négatif, statut ou
            source hors liste fermée.
    """
    try:
        div_id = portfolio_service.add_dividend(
            account_id=account_id,
            ticker=ticker,
            pay_date=pay_date,
            amount=amount,
            status=status,
            source=source,
        )
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "ok", "id": div_id}


def update_dividend(
    div_id: int,
    account_id: int,
    ticker: str,
    pay_date: str,
    amount: float,
    status: str = "confirmed",
    source: str = "manual",
) -> dict:
    """Remplace un dividende existant (tous les champs).

    Args:
        div_id: identifiant du dividende (voir `list_dividends`).
        account_id: compte d'accueil.
        ticker: symbole Yahoo.
        pay_date: date de versement ISO `AAAA-MM-JJ`.
        amount: montant total encaissé, positif ou nul.
        status: `"proposed"` ou `"confirmed"`.
        source: `"manual"` ou `"yahoo"`.

    Returns:
        `{"status": "ok", "id": int}`. Identique à
        `PUT /api/portfolio/dividends/{div_id}`.

    Raises:
        ToolError: dividende inconnu, compte inconnu, ou champ invalide.
    """
    try:
        portfolio_service.update_dividend(
            div_id,
            account_id=account_id,
            ticker=ticker,
            pay_date=pay_date,
            amount=amount,
            status=status,
            source=source,
        )
    except portfolio_data.NotFoundError as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "ok", "id": div_id}


def delete_dividend(div_id: int) -> dict:
    """Supprime un dividende.

    Args:
        div_id: identifiant du dividende (voir `list_dividends`).

    Returns:
        `{"status": "deleted", "id": int}`. Identique à
        `DELETE /api/portfolio/dividends/{div_id}`.

    Raises:
        ToolError: dividende inconnu.
    """
    try:
        portfolio_service.delete_dividend(div_id)
    except portfolio_data.NotFoundError as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "deleted", "id": div_id}


def list_positions(account_id: int | None = None, tag: str | None = None) -> list[dict]:
    """Positions **recalculées** depuis les transactions (quantité, PRU, coût).

    Les positions ne sont jamais saisies : elles sont dérivées des transactions
    (consolidées « comme une entreprise »). Les positions soldées (quantité
    nulle) sont omises. Aucune valorisation de marché ici (elle vit dans
    `get_portfolio_summary`). Liste **vide** si le portefeuille n'a aucune
    transaction (pas d'erreur).

    Args:
        account_id: compte à filtrer ; `null` (défaut) = vue consolidée
            « Tous les comptes ».
        tag: étiquette à filtrer (#17.6) ; `null` (défaut) = toutes. Une position
            étiquetée porte une liste `tags` (ses étiquettes distinctes).

    Returns:
        Liste de positions triées par coût décroissant, chacune portant
        `ticker`, `quantity`, `pru`, `cost_basis`, `realized`, `tags`. Identique
        à `GET /api/portfolio/positions`.
    """
    return serialize.portfolio_positions_to_list(portfolio_service.positions(account_id, tag))


def list_portfolio_tags(account_id: int | None = None) -> list[str]:
    """Liste les étiquettes du portefeuille (portefeuilles virtuels, #17.6).

    Une étiquette regroupe des transactions en un portefeuille virtuel (ex.
    « Actions dividende »), sans créer de compte. La liste est le **distinct**
    des étiquettes portées par les transactions, triée (insensible à la casse).

    Args:
        account_id: restreint la liste au compte donné ; `null` (défaut) = toutes
            les étiquettes de l'espace.

    Returns:
        Liste de libellés d'étiquettes. Identique au champ `tags` de
        `GET /api/portfolio/tags`. Liste vide si aucune étiquette.
    """
    return portfolio_service.tags(account_id)


def get_portfolio_summary(
    account_id: int | None = None,
    benchmark: str | None = None,
    period: str | None = None,
    tag: str | None = None,
) -> dict:
    """Résumé de performance du portefeuille face à un benchmark (TWR).

    Assemble la courbe **TWR** du portefeuille et celle du benchmark
    (buy-and-hold), 4 KPI (valeur totale, montant investi, Total Return,
    dividendes + rendement), la répartition par compte et les Top/Flop N
    positions. Les prix viennent du cache local : aucun appel réseau n'est
    refait si les cours y sont déjà.

    Args:
        account_id: compte à résumer ; `null` (défaut) = vue consolidée.
        benchmark: ticker du benchmark ; `null` = défaut de la méthode
            (<<BENCHMARK_DEFAULT>>). Benchmarks curés proposés :
            <<BENCHMARKS>>. Un ticker libre est accepté même hors de cette liste.
        period: fenêtre d'analyse. Valeurs admises : <<PERIODS>> ; `null` =
            défaut (`config.PORTFOLIO_PERIOD_DEFAULT`, soit <<PERIOD_DEFAULT>>).
        tag: étiquette à résumer (#17.6) ; `null` (défaut) = toutes. Restreint le
            résumé à un **portefeuille virtuel** (les transactions étiquetées),
            combinable avec `account_id`.

    Returns:
        Payload du résumé (`dates`, `kpis`, `accounts`, `top`, `flop`,
        `warnings`…). Identique à `GET /api/portfolio/summary`.

    Raises:
        ToolError: période inconnue ou benchmark introuvable sur Yahoo.
    """
    try:
        summary = portfolio_service.summary(account_id, benchmark, period, tag)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return serialize.portfolio_summary_to_dict(summary)


def get_portfolio_risk(
    account_id: int | None = None,
    benchmark: str | None = None,
    period: str | None = None,
    tag: str | None = None,
) -> dict:
    """Risque du portefeuille : drawdown face au benchmark + corrélations (#17.3).

    Renvoie la courbe de **drawdown** du portefeuille (aire, rouge) et du
    benchmark (comparaison), les **métriques de drawdown** (perte maximale,
    baisse en cours, plus longue récupération en jours, volatilité réalisée,
    meilleur et pire mois) et la **matrice de corrélation** entre les lignes
    détenues (rendements log quotidiens sur la fenêtre). Réutilise le TWR du
    résumé : aucun appel réseau supplémentaire si les cours sont en cache.

    Les titres dont l'historique est trop court (`config.PORTFOLIO_CORR_MIN_OBS`
    observations) sont **écartés** de la matrice et listés dans `correlation
    .excluded` (jamais un zéro trompeur).

    Args:
        account_id: compte à analyser ; `null` (défaut) = vue consolidée.
        benchmark: ticker de comparaison (voir `get_portfolio_summary`).
        period: fenêtre d'analyse (voir `get_portfolio_summary`).
        tag: étiquette à analyser (#17.6) ; `null` (défaut) = toutes.

    Returns:
        Payload (`dates`, `drawdown`, `benchmark_drawdown`, `metrics`,
        `benchmark_metrics`, `months`, `correlation`, `warnings`). Identique à
        `GET /api/portfolio/risk`.

    Raises:
        ToolError: période inconnue ou benchmark introuvable sur Yahoo.
    """
    try:
        risk = portfolio_service.risk(account_id, benchmark, period, tag)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return serialize.portfolio_risk_to_dict(risk)


def test_portfolio_correlation(
    ticker: str,
    account_id: int | None = None,
    benchmark: str | None = None,
    period: str | None = None,
    tag: str | None = None,
) -> dict:
    """Test de corrélation : impact d'un titre candidat sur le portefeuille (#17.3).

    Corrèle le `ticker` candidat (rendements log quotidiens, fenêtre de la
    période) à chaque ligne DÉTENUE du périmètre, dans l'ordre des colonnes de la
    matrice de corrélation (`get_portfolio_risk`), puis renvoie la **corrélation
    moyenne** hors diagonale avant (`current_avg`) et après (`new_avg`) ajout du
    candidat, avec le `delta` signé : un titre peu corrélé ABAISSE la moyenne
    (diversification), un titre très corrélé la RELÈVE.

    Args:
        ticker: code du titre à tester (obligatoire, ex. `MC.PA`).
        account_id: compte à analyser ; `null` (défaut) = vue consolidée.
        benchmark: ticker de comparaison (voir `get_portfolio_summary`).
        period: fenêtre d'analyse (voir `get_portfolio_summary`).
        tag: étiquette à analyser (#17.6) ; `null` (défaut) = toutes.

    Returns:
        Payload (`ticker`, `tickers`, `row`, `obs`, `current_avg`, `new_avg`,
        `delta`, `warning`). `tickers`/`row` sont alignés (une corrélation par
        ligne détenue) ; `None` = historique commun insuffisant.

    Raises:
        ToolError: ticker vide, introuvable, déjà détenu, périmètre sans ligne,
            période inconnue ou benchmark introuvable.
    """
    try:
        result = portfolio_service.correlation_test(account_id, benchmark, period, tag, ticker)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return serialize.portfolio_correlation_test_to_dict(result)


def get_portfolio_performance(
    account_id: int | None = None,
    benchmark: str | None = None,
    period: str | None = None,
    tag: str | None = None,
    view: Literal["summary", "full"] = "summary",
) -> dict:
    """Performance du portefeuille (#17.4) : stats pondérées, mensuels, rétrospective.

    Renvoie la synthèse fondamentale pondérée par la valeur de marché, les
    tableaux mensuels portefeuille + benchmark, la contribution par entreprise,
    les ratios ajustés au risque (Sharpe/Sortino sur TTM, 3A, 5A, MAX) et la
    rétrospective des points d'entrée/sortie. Les prix viennent du cache local.

    Args:
        account_id: compte à analyser ; `null` (défaut) = vue consolidée.
        benchmark: ticker du benchmark ; `null` = défaut de la méthode
            (<<BENCHMARK_DEFAULT>>). Benchmarks curés : <<BENCHMARKS>>.
        period: fenêtre d'analyse. Valeurs admises : <<PERIODS>> ; `null` =
            défaut (`config.PORTFOLIO_PERIOD_DEFAULT`, soit <<PERIOD_DEFAULT>>).
        tag: étiquette à analyser (#17.6) ; `null` (défaut) = toutes.
        view: niveau de détail. `"summary"` (défaut) remplace toute liste de plus
            de `config.MCP_SUMMARY_MAX_LIST` éléments par
            `{"omitted": true, "length": n}` ; `"full"` renvoie le payload tel
            quel (identique à la route).

    Returns:
        Payload de la page Performance (`stats`, `monthly`, `contributions`,
        `risk_adjusted`, `retrospective`, `table`, `warnings`). Identique à
        `GET /api/portfolio/performance` en `view="full"`.

    Raises:
        ToolError: période inconnue ou benchmark introuvable sur Yahoo.

    Voir aussi `get_portfolio_summary` (vue d'ensemble TWR) et `list_accounts`
    pour retrouver un `account_id`.
    """
    try:
        perf = portfolio_service.performance(account_id, benchmark, period, tag)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    payload = serialize.portfolio_performance_to_dict(perf)
    if validate_view(view) == "full":
        return payload
    return compact_long_lists(payload)


def get_portfolio_dividends(
    account_id: int | None = None,
    tag: str | None = None,
    view: Literal["summary", "full"] = "summary",
) -> dict:
    """Page Dividende du portefeuille (#17.5) : revenu, KPI agrégés, pilotage.

    Renvoie le revenu par année / mois / payeur (confirmé et proposé distingués),
    les KPI (rendement courant, yield on cost, payout, shareholder yield avec
    leur couverture), la contribution du dividende à la performance (double TWR)
    et le tableau par ligne (rendement sur coût, croissance 5 ans, payout).

    Args:
        account_id: compte à analyser ; `null` (défaut) = vue consolidée.
        tag: étiquette à analyser (#17.6) ; `null` (défaut) = toutes.
        view: niveau de détail. `"summary"` (défaut) remplace toute liste de plus
            de `config.MCP_SUMMARY_MAX_LIST` éléments par
            `{"omitted": true, "length": n}` ; `"full"` renvoie le payload tel
            quel (identique à la route).

    Returns:
        Payload de la page Dividende (`income`, `stats`, `stat_groups`,
        `concentration`, `lines`, `warnings`). Identique à
        `GET /api/portfolio/dividend-metrics` en `view="full"`.

    Voir aussi `get_portfolio_performance` (contribution du dividende) et
    `list_portfolio_tags` pour découvrir les étiquettes disponibles.
    """
    page = portfolio_service.dividend_page(account_id=account_id, tag=tag)
    payload = serialize.portfolio_dividend_page_to_dict(page)
    if validate_view(view) == "full":
        return payload
    return compact_long_lists(payload)


def get_holding_performance(
    ticker: str,
    benchmark: str | None = None,
    view: Literal["summary", "full"] = "summary",
) -> dict:
    """Performance cumulée d'un titre face au benchmark (modale Performance, #17.4).

    En `view="summary"` (défaut), renvoie un **résumé chiffré** : performance
    cumulée finale du titre et du benchmark (mesurées depuis le premier point
    commun aux deux séries, comme la page), dates de début/fin et CAGR du titre
    (seulement si l'historique couvre au moins un an). La courbe jour par jour
    n'est présente qu'en `view="full"` : en `summary`, `chart` et
    `benchmark_curve` sont remplacés par `{"omitted": true, "length": n}`.

    Args:
        ticker: code du titre (obligatoire, ex. `RI.PA`).
        benchmark: ticker de comparaison ; `null` = défaut de la méthode
            (<<BENCHMARK_DEFAULT>>).
        view: `"summary"` (défaut) ou `"full"` (courbe complète, identique à la
            route).

    Returns:
        En `summary`, un dict `ticker`, `benchmark`, `summary` (`start_date`,
        `end_date`, `perf_pct`, `benchmark_perf_pct`, `cagr_pct`) et les deux
        séries remplacées par leur marqueur. En `full`, le payload de
        `GET /api/portfolio/security` (`chart`, `benchmark_curve`).

    Raises:
        ToolError: ticker vide ou introuvable (titre ou benchmark).

    Voir aussi `get_portfolio_performance` (contribution du titre dans le
    portefeuille) et `list_positions` pour connaître les titres détenus.
    """
    try:
        detail = portfolio_service.security_detail(ticker, benchmark)
    except yahoo.TickerNotFound as exc:
        raise ToolError(f"Ticker introuvable : {exc}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    payload = serialize.security_detail_to_dict(detail)
    if validate_view(view) == "full":
        return payload
    summary = _holding_summary(payload)
    compacted = compact_long_lists(payload)
    # 4.3 : la courbe n'est servie qu'en `full`, quelle que soit sa longueur
    # (une série courte resterait sinon dans le résumé, contrairement au contrat).
    chart = payload.get("chart") or {}
    compacted["chart"] = {
        "omitted": True,
        "length": len(chart.get("dates") or []),
    }
    compacted["benchmark_curve"] = {
        "omitted": True,
        "length": len(payload.get("benchmark_curve") or []),
    }
    compacted["summary"] = summary
    return compacted


def _common_anchor(prices: list[float | None], bench: list[float | None]) -> int | None:
    """Premier indice où titre ET benchmark ont une valeur exploitable (> 0).

    La page Performance ancre les deux courbes au premier point commun : partir
    du premier point de chacune fausserait la comparaison quand le benchmark
    démarre après le titre (ETF récent, par exemple).
    """
    for index, (price, bench_value) in enumerate(zip(prices, bench, strict=False)):
        if price is not None and bench_value is not None:
            if float(price) > 0 and float(bench_value) > 0:
                return index
    return None


def _first_last(values: list[float | None]) -> tuple[float, float] | None:
    """Première et dernière valeur NON NULLE d'une série (None si < 2 points)."""
    present = [float(v) for v in values if v is not None]
    if len(present) < 2:
        return None
    return present[0], present[-1]


def _series_perf_pct(values: list[float | None]) -> float | None:
    """Performance cumulée (%) du premier au dernier point non nul."""
    bounds = _first_last(values)
    if bounds is None or bounds[0] <= 0:
        return None
    return round((bounds[1] / bounds[0] - 1.0) * 100.0, 2)


def _holding_summary(payload: dict) -> dict:
    """Résumé chiffré d'un détail de titre (à partir du payload sérialisé).

    Calculé AVANT l'élagage des listes. Les deux performances partent du premier
    point commun aux séries (invariant de la page), et le CAGR n'est renvoyé que
    si l'historique ainsi ancré couvre au moins 365 jours (en deçà, une
    annualisation serait trompeuse).
    """
    chart = payload.get("chart") or {}
    dates = list(chart.get("dates") or [])
    prices = list(chart.get("price_adj") or [])
    bench_curve = list(payload.get("benchmark_curve") or [])

    anchor = _common_anchor(prices, bench_curve)
    if anchor is None:
        start_date = dates[0] if dates else None
        title_series = prices
        bench_series = bench_curve
    else:
        start_date = dates[anchor] if anchor < len(dates) else (dates[0] if dates else None)
        title_series = prices[anchor:]
        bench_series = bench_curve[anchor:]
    end_date = dates[-1] if dates else None

    cagr_pct = None
    bounds = _first_last(title_series)
    if bounds is not None and start_date and end_date and bounds[0] > 0:
        days = (dt.date.fromisoformat(end_date) - dt.date.fromisoformat(start_date)).days
        if days >= 365:
            years = days / 365.25
            cagr_pct = round(((bounds[1] / bounds[0]) ** (1.0 / years) - 1.0) * 100.0, 2)

    return {
        "start_date": start_date,
        "end_date": end_date,
        "perf_pct": _series_perf_pct(title_series),
        "benchmark_perf_pct": _series_perf_pct(bench_series),
        "cagr_pct": cagr_pct,
    }


def _inject_doc_tokens() -> None:
    """Injecte les périodes/benchmarks dans les docstrings depuis `config`.

    Motif identique à `screener.py` : les énumérations (périodes admises,
    benchmarks curés) viennent de la **SOURCE UNIQUE** (`config.py`) et non d'un
    littéral en dur qui pourrait dériver silencieusement de la route
    `GET /api/portfolio/benchmarks`. Appliqué à toutes les docstrings qui
    portent les jetons — la description lue par l'IA ne doit jamais montrer un
    `<<…>>` non résolu.
    """
    replacements = {
        "<<PERIODS>>": ", ".join(f"`{p}`" for p in config.PORTFOLIO_PERIODS),
        "<<PERIOD_DEFAULT>>": f"`{config.PORTFOLIO_PERIOD_DEFAULT}`",
        "<<BENCHMARK_DEFAULT>>": f"`{config.PORTFOLIO_BENCHMARK_DEFAULT}`",
        "<<BENCHMARKS>>": ", ".join(
            f"`{b['ticker']}` ({b['label']})" for b in config.PORTFOLIO_BENCHMARKS
        ),
    }
    for fn in (get_portfolio_summary, get_portfolio_performance, get_holding_performance):
        doc = fn.__doc__ or ""
        for token, value in replacements.items():
            doc = doc.replace(token, value)
        fn.__doc__ = doc


# Les périodes/benchmarks sont injectés dans la docstring depuis la SOURCE UNIQUE
# (`config.py`) : aucune énumération en dur qui pourrait dériver de la route.
_inject_doc_tokens()


def register(server) -> None:
    """Enregistre les outils du portefeuille sur le serveur MCP."""
    for fn in (
        list_accounts,
        create_account,
        delete_account,
        list_transactions,
        add_transaction,
        update_transaction,
        delete_transaction,
        list_dividends,
        add_dividend,
        update_dividend,
        delete_dividend,
        list_positions,
        list_portfolio_tags,
        get_portfolio_summary,
        get_portfolio_risk,
        test_portfolio_correlation,
        get_portfolio_performance,
        get_portfolio_dividends,
        get_holding_performance,
    ):
        server.tool()(fn)
