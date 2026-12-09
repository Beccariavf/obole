"""Outil MCP `get_stock_analysis` — fiche d'une valeur.

Délègue à `services/analysis.analyze_ticker` (fetch + analyse) puis sérialise via
`services/serialize.analysis_to_dict`. En `view="full"` le payload est celui de la
route `GET /api/stock/{ticker}` ; en `view="summary"` (défaut) la série de prix
(`chart`) est omise.
"""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from obole.data import yahoo
from obole.mcp.tools._shared import chart_enabled
from obole.services import analysis as analysis_service
from obole.services import serialize
from obole.services import watchlist as watchlist_service


def get_stock_analysis(ticker: str, view: Literal["summary", "full"] = "summary") -> dict:
    """Analyse complète d'une action/ETF selon la méthode « droite d'Obole ».

    Régresse ln(cours) sur le temps puis en déduit la distance σ à la droite
    (valorisation), la performance annualisée, l'écart-type (volatilité), les
    potentiels à 5 et 10 ans, la tendance (moyennes mobiles) et les comptes.
    Utilise le cache local (aucun appel réseau si les prix sont récents).

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"` pour Pernod Ricard).
        view: niveau de détail. `"summary"` (défaut) omet la série de prix du graphe
            (`chart`, ~90 % du payload) et les saisies manuelles brutes
            (`fundamentals.manual_entries`) — suffisant pour raisonner sur les
            indicateurs, les multiples et les comptes. `"full"` inclut la série de
            prix complète (nécessaire seulement pour tracer le graphe).

    Returns:
        Le payload de la fiche : identité, indicateurs (avec libellés et polarité),
        régression, comptes, synthèse, avertissements — et, en `view="full"`
        uniquement, les séries du graphe. Identique à `GET /api/stock/{ticker}`
        (sauf `chart` et `manual_entries` omis en `summary`). Le bloc `watch` porte
        le tier de la valeur dans la watchlist et sa fenêtre de confiance (`ref`,
        `ref_stats`), ou `null` si elle n'est pas suivie / sans référence.

        Trois blocs portent la lecture « investisseur » sans série temporelle :

        - `market` : pour chaque série disponible (`p_fcf`, `p_s`, `p_b` en
          multiples, `div_yield`, `sh_yield` en %), `now`, `median_10y`,
          `min_10y`, `max_10y`, `percentile_10y`, `as_of` sur les 10 dernières
          années. `percentile_10y` est la part des valeurs de la fenêtre ≤ la
          valeur actuelle (0-100), un fait, pas un verdict. `now` est au **cours
          du jour** ; `as_of` en donne la date (antérieure au dernier cours si la
          série a un trou). Le sens du centile dépend de la clé : haut = cher pour
          `p_fcf`/`p_s`/`p_b`, haut = rendement élevé (bon marché) pour
          `div_yield`/`sh_yield`. `sh_yield` = dividende + rachats (égal à
          `div_yield` quand il n'y a pas de rachats). Les valeurs brutes `p_*` ne
          sont **pas comparables entre elles** ; seuls les centiles le sont. Une
          série absente n'a pas de clé. Ne pas confondre `market` (cours du jour)
          avec les multiples de la carte de synthèse (exercice comptable), ni avec
          le prix juste de référence.
        - `risk_now` : instantané « du jour » de la section Risque (les sept
          scalaires de `chart.risk.now`) — chute depuis le plus haut, volatilité
          et son centile, 12-1 du titre et du CAC 40 (champs `bench_*` à `null`
          si le benchmark est indisponible).
        - `regression` : `raw` (valorisation, cours bruts) et `adjusted`
          (performance, dividendes réinvestis), chacun `{a, b, sigma, start,
          end, n_points, line_now, plus1, minus1, plus2, minus2, slope_pct}` —
          `line_now` est la droite au dernier cours, les bandes `±1σ`/`±2σ` ses
          enveloppes `line_now·e^{±kσ}`. `regression.raw` est la droite d'Obole
          sur tout l'historique : elle ne coïncide pas avec le « prix juste » de
          la synthèse (fenêtre de référence). Les clés historiques
          (`perf_annual_raw`, `start`, `end`, `n_points`) restent.

    Raises:
        ToolError: ticker vide, introuvable, ou historique trop court.
    """
    ticker = (ticker or "").strip()
    if not ticker:
        raise ToolError("Ticker requis")
    try:
        analysis, prices = analysis_service.analyze_ticker(ticker)
    except yahoo.TickerNotFound:
        raise ToolError(f"Ticker introuvable : {ticker}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    include_chart = chart_enabled(view)
    payload = serialize.analysis_to_dict(
        analysis,
        prices,
        include_chart=include_chart,
        # Le benchmark sert aussi le résumé (`risk_now`) : un seul appel par
        # requête, servi par le cache TTL de `services/analysis`.
        benchmark=analysis_service.benchmark_prices(),
    )
    # État watchlist (#25) : même décoration que la route `/api/stock`, pour que
    # l'IA voie le tier et la fenêtre de confiance de la valeur qu'elle analyse.
    return watchlist_service.decorate_stock_payload(payload, analysis.identity.ticker, prices)


def register(server) -> None:
    """Enregistre l'outil sur le serveur MCP."""
    server.tool()(get_stock_analysis)
